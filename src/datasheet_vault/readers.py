"""
readers.py — the document readers the pipeline can use, and whether each is available here.

Each reader declares what it produces, what it costs, how to install it and how to check it.
`dsvault doctor` prints this table; ingest and sidecars ask `usable()` before using a reader, so
a machine without Docling degrades to pypdf text plus pdfplumber tables instead of failing.
Precision figures are from `eval/compare_readers.py` on a 232-document library (2026-09-25)
against TI's parametric export; they describe that library, not a guarantee.
"""
import importlib.util
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache

from datasheet_vault import config

TEXT, TABLES, REGISTERS, PAGE1, PROSE, OCR = (
    "text", "spec tables", "register maps", "page-1 facts", "prose claims", "OCR text")


@dataclass(frozen=True)
class Reader:
    name: str
    produces: tuple
    cost: str
    install: str
    precision: str
    role: str                 # "primary" or "fallback"


READERS = (
    Reader("docling", (TEXT, TABLES, REGISTERS, PAGE1, PROSE),
           "~2 GB with models; 5-15 s/page on CPU", "pip install 'datasheet-vault[docling]' "
           "(or a separate venv named by docling_python)",
           "page-1 90 exact / 25 wrong of 159; prose precision 93 %, recall 57 %; registers "
           "312 of 376 addressed", "primary"),
    Reader("rapidocr", (OCR,), "~200 MB; runs inside Docling, ~3x its time",
           "pip install 'datasheet-vault[ocr]' (into Docling's environment)",
           "for image-only PDFs; values flagged `ocr`", "primary"),
    Reader("pdfplumber", (TABLES, REGISTERS, PAGE1), "installed with the package; ~30 s/document",
           "core dependency",
           "page-1 87 exact / 28 wrong of 159; puts TYP into MIN on ~23 % of TI table rows",
           "fallback"),
    Reader("pypdf", (TEXT,), "installed with the package; fast", "core dependency",
           "text layer as-is; used where Docling runs words together", "fallback"),
    Reader("pdftotext", (PROSE,), "external binary (poppler); ~0.2 s/document",
           "apt install poppler-utils / brew install poppler / conda install poppler",
           "prose precision 92 %, recall 52 %", "fallback"),
)
BY_NAME = {r.name: r for r in READERS}


def _probe(python: str, module: str) -> str | None:
    """Version of `module` importable by another interpreter, or None."""
    try:
        r = subprocess.run([python, "-c", f"import importlib.metadata as m; print(m.version('{module}'))"],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _local(dist: str) -> str | None:
    if importlib.util.find_spec(dist.replace("-", "_")) is None:
        return None
    try:
        from importlib.metadata import version
        return version(dist)
    except Exception:                                      # noqa: BLE001 — found but unversioned
        return "?"


@lru_cache(maxsize=None)
def check(name: str) -> tuple[bool, str]:
    """(available, where / version) for one reader. Cheap except for a separate Docling venv."""
    if name in ("docling", "rapidocr"):
        dist = "docling" if name == "docling" else "rapidocr"
        v = _local(dist)
        if v:
            return True, f"{v} (this environment)"
        alt = config.docling_python()
        if alt:
            v = _probe(alt, dist)
            return (True, f"{v} ({alt})") if v else (False, f"not importable by {alt}")
        return False, "not installed"
    if name in ("pdfplumber", "pypdf"):
        v = _local(name)
        return (True, v) if v else (False, "not installed")
    if name == "pdftotext":
        p = shutil.which("pdftotext")
        return (True, p) if p else (False, "not on PATH")
    raise KeyError(name)


def usable(name: str, cfg: dict | None = None) -> bool:
    """Installed here and, if a vault config is given, enabled in it."""
    if cfg is not None and not config.reader_enabled(cfg, name):
        return False
    return check(name)[0]


def report(cfg: dict | None = None) -> list[dict]:
    rows = []
    for r in READERS:
        ok, detail = check(r.name)
        rows.append({"reader": r, "available": ok, "detail": detail,
                     "enabled": cfg is None or config.reader_enabled(cfg, r.name)})
    return rows


def missing_effects(rows) -> list[str]:
    """What the pipeline does without each unavailable or disabled reader, in the user's terms."""
    off = {r["reader"].name for r in rows if not (r["available"] and r["enabled"])}
    out = []
    if "docling" in off:
        out.append("no Docling: text from pypdf, spec tables and registers from pdfplumber "
                   "(lower precision, see above)")
    if "rapidocr" in off:
        out.append("no OCR: image-only PDFs get a card and `no_text_layer`, nothing to search")
    if "pdfplumber" in off and "docling" in off:
        out.append("no table reader at all: no spec rows or registers")
    if "pdftotext" in off and "docling" in off:
        out.append("no prose reader: no values from the Features/Description text")
    return out
