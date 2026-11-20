"""
doctypes.py — what kind of document a PDF is, and which sidecar elements that kind gets.

Detection, first hit wins:
  1. a person's choice: `doc_type_override` on the card (or the `doc_type` column of a filing plan)
  2. the folder: anything under Papers/ is a paper
  3. the file name (vendor conventions: _UM_, TRM, AN1200, errata …)
  4. page-1 markers in the first lines of the page (title block): "Application Note", "Errata",
     "User Manual", "Reference Manual", a DOI or arXiv id
  5. otherwise a datasheet
"""
import re
from pathlib import Path

# which elements each type gets in its .data.json; text (.text.txt) and a card/note always
PROFILES = {
    "datasheet":        {"spec_rows": True, "params": True, "registers": True},
    "user_manual":      {"spec_rows": True, "params": False, "registers": True},
    "reference_manual": {"spec_rows": True, "params": False, "registers": True},
    "app_note":         {"spec_rows": True, "params": False, "registers": False},
    "errata":           {"spec_rows": False, "params": False, "registers": False},
    "paper":            {"spec_rows": False, "params": False, "registers": False},
}
TYPES = tuple(PROFILES)

_BY_NAME = (
    ("user_manual", re.compile(r"(?i)(^|[_ -])UM([_ -]|$)|user.?manual|user.?guide")),
    ("errata", re.compile(r"(?i)errata")),
    ("reference_manual", re.compile(r"(?i)TRM|reference.?manual")),
    ("app_note", re.compile(r"(?i)^AN[_ -]?\d|application.?note|^an\d|app.?note|^dn\d|^slva|^swra|^TB\d")),
)
_DOI = re.compile(r"(?i)\b(doi:?\s*|https?://(dx\.)?doi\.org/)?10\.\d{4,9}/\S+|\barXiv:\s*\d{4}\.\d{4,5}")
_ABSTRACT = re.compile(r"(?i)\babstract\b")
_AFFILIATION = re.compile(r"(?i)[\w.+-]+@[\w-]+\.[\w.]+|\buniv(ersity|ersit[àäé]|\.)|\binstitut(e|o)?\b|"
                          r"\bdepartment of\b|\bschool of\b|\bfaculty of\b|\bacademy of\b|"
                          r"\bindex terms\b|^\s*keywords\s*[:—–-]", re.M)
# looked for in the title block only: a datasheet's page 1 often *mentions* an app note or a
# user guide further down ("see application note AN-1234"), which must not re-type it
_BY_PAGE1 = (
    ("errata", re.compile(r"(?i)^\s*(silicon\s+)?errata(\s+sheet)?\b|\berrata\s+sheet\b")),
    ("app_note", re.compile(r"(?i)^\s*application\s+note\b")),
    ("user_manual", re.compile(r"(?i)^\s*user'?s?\s+(manual|guide)\b")),
    ("reference_manual", re.compile(r"(?i)^\s*(technical\s+)?reference\s+manual\b")),
)
TITLE_LINES = 12
MIN_TEXT = 200          # a page with less text than this is a cover sheet or blank leaf


def first_text_page(pages, limit=3) -> str:
    """Page 1, joined with the pages after it up to the first with real text (at most `limit`):
    a blank leaf or publisher's cover sheet says little, but what a cover says ("Application
    Note: …") still counts."""
    out = []
    for p in list(pages)[:limit]:
        out.append(p or "")
        if len((p or "").strip()) >= MIN_TEXT:
            break
    return "\n".join(out)


def by_name(stem: str):
    for kind, rx in _BY_NAME:
        if rx.search(stem):
            return kind, f"file name /{rx.pattern[:24]}…/"
    return None, None


def _paper(text: str):
    """A DOI or arXiv id anywhere on page 1, or an abstract with an author affiliation (an email
    address, a university or institute) or a keyword line in the first 40 lines. Vendor app notes
    have abstracts but no affiliations or keywords."""
    m = _DOI.search(text or "")
    if m:
        return f"page 1: {m.group(0)[:40]}"
    head = "\n".join([ln for ln in (text or "").splitlines() if ln.strip()][:40])
    if _ABSTRACT.search(head) and _AFFILIATION.search(head):
        return "page 1: abstract and author affiliation"
    return None


def by_page1(text: str):
    why = _paper(text)
    if why:
        return "paper", why
    head = [ln for ln in (text or "").splitlines() if ln.strip()][:TITLE_LINES]
    for kind, rx in _BY_PAGE1:
        for ln in head:
            if rx.search(ln):
                return kind, f"page 1: {ln.strip()[:60]!r}"
    return None, None


def detect(pdf: Path, page1: str = "", override: str | None = None):
    """-> (type, evidence)."""
    if override in PROFILES:
        return override, "set by a person"
    if "Papers" in pdf.parts:
        return "paper", "in Papers/"
    kind, why = by_name(pdf.stem)
    if kind:
        return kind, why
    kind, why = by_page1(page1)
    if kind:
        return kind, why
    return "datasheet", "default"


def profile(kind: str) -> dict:
    return PROFILES.get(kind, PROFILES["datasheet"])
