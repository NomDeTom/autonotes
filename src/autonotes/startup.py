"""
startup.py — the start-up voltage of a boost or buck-boost converter (`vstart`).

The input a converter needs before it will start, which can be well above the `vin` minimum it
keeps running at (TPS61022: runs down to 0.5 V, starts at 1.8 V). It is read from what a datasheet
states as such: a spec-table row, or the feature list on the first pages. An undervoltage-lockout
threshold is not taken as one.

`max` is the input at which the part is stated to start, `typ` the typical figure when the table
gives one, and `min` is always empty.
"""
import re

from autonotes.keyvalues import conditions, corrected, footnote

TOPOLOGIES = ("boost", "buck-boost")
PROSE_PAGES = (1, 2, 3)

# compared with the spaces and hyphens removed: some readers drop them ("Minimuminputvoltageatstartup")
_ROW = re.compile(r"startupvoltage|startupinputvoltage|input(?:voltage|range|voltagerange)(?:for|at)startup"
                  r"|supplyvoltageforstartup|input(?:voltage)?range,?coldstart")
_ROW_NOT = re.compile(r"after(?:start|device)|once|before|charg|softstart|threshold|current|battery")
_NUM = r"(\d{1,2}(?:\.\d+)?)\s*-?\s*V\b"
_START = r"start[\s-]*up"
_PROSE = (
    re.compile(_NUM + r"\s+min(?:imum)?\s+input\s+voltage\s+for\s+" + _START, re.I),
    re.compile(r"min(?:imum)?\s+input\s+voltage\s+for\s+" + _START + r"\s*:\s*" + _NUM, re.I),
    re.compile(r"(?<!soft )(?<!soft-)" + _START + r"\s+(?:input\s+)?voltage\s*:?\s*" + _NUM, re.I),
    re.compile(_NUM + r"\s+low\s+" + _START + r"\s+input\s+voltage", re.I),
    re.compile(_NUM + r"\s+min(?:imum)?\s+" + _START + r"\s+voltage", re.I),
    re.compile(r"startup\s*into\s*load\s*at\s*(\d\.\d+)\s*-?\s*V", re.I),
)


def _squash(s):
    return re.sub(r"[\s\-‐‑–]+", "", str(s or "").lower())


def from_rows(rows, pages=None):
    """The table's own figure as {typ, max, page, extractor}. Several rows (temperature ranges,
    variants) give the highest, which is the input that starts every one of them."""
    found = []
    for r in rows or []:
        name = _squash(r.get("parameter"))
        blob = name + _squash(r.get("conditions"))
        if (r.get("unit") or "") != "V" or not _ROW.search(blob) or _ROW_NOT.search(name):
            continue
        # a range's low end is the input needed; its high end is only the operating maximum
        is_range = "range" in name and r.get("min") is not None
        top = r.get("min") if is_range else next(
            (r[k] for k in ("max", "typ", "min") if r.get(k) is not None), None)
        if top is None or not 0 < top < 60:
            continue
        found.append({"typ": None if is_range else r.get("typ"), "max": top, "page": r.get("page"),
                      "extractor": r.get("extractor"), "conditions": conditions(r),
                      "note": footnote(r, pages or {})})
    return max(found, key=lambda f: f["max"]) if found else None


def from_prose(pages):
    """The figure in the feature list as {max, page}."""
    for n in PROSE_PAGES:
        text = " ".join((pages.get(n) or "").split())
        for pattern in _PROSE:
            m = pattern.search(text)
            if m and 0 < float(m.group(1)) < 60:
                return {"max": float(m.group(1)), "page": n}
    return None


def param(topology, rows, pages, fixes=None):
    """The `vstart` entry for `params`, or None when neither the datasheet nor the card's `fix`
    (`vstart`, `vstart_typ`, `vstart_max`, `vstart_note`) states one."""
    entry = corrected(_stated(rows, pages) if topology in TOPOLOGIES else None, "vstart", "V", fixes)
    return {**entry, "doc_min": None, "doc_max": entry["max"], "doc_confidence": entry["confidence"]} \
        if entry else None


def _stated(rows, pages):
    row, prose = from_rows(rows, pages), from_prose(pages)
    readings = []
    if row:
        readings.append({"source": "table", "extractor": row["extractor"], "page": row["page"],
                         "conditions": row["conditions"], "min": None, "typ": row["typ"], "max": row["max"]})
    if prose:
        readings.append({"source": "prose", "extractor": "pypdf", "page": prose["page"],
                         "conditions": None, "min": None, "typ": None, "max": prose["max"]})
    if row:
        typ, top, page = row["typ"], row["max"], row["page"]
        # the feature list may quote the typical figure (MCP1640: 0.65 V typ, 0.8 V max)
        confidence = "high" if prose and prose["max"] in (typ, top) else "medium"
    elif prose:
        typ, top, page, confidence = None, prose["max"], prose["page"], "medium"
    else:
        return None
    return {"key": "vstart", "min": None, "typ": typ, "max": top, "unit": "V",
            "conditions": row["conditions"] if row else None, "note": row["note"] if row else None,
            "readings": readings,
            "disagreement": None, "flags": [], "page": page, "confidence": confidence,
            "contested": False}
