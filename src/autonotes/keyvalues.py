#!/usr/bin/env python
"""
keyvalues.py — key values a vault defines for itself, in `<vault>/autonotes.toml`:

    [[params]]
    key = "iq"                              # its name in the database and on the cards
    unit = "µA"                             # readings are converted to it
    rows = ["quiescent current"]            # spec-table rows to read
    not = ["shutdown", "disabled"]          # ... except these
    text = ["{value} quiescent current"]    # feature-list wordings, pages 1-3 (optional)
    topology = ["boost", "buck-boost"]      # only these parts (optional); also `product_type`
    pick = "max"                            # of several rows, the highest (default) or "min"

Case, spaces and hyphens do not matter in `rows` and `not`. Each value is stored in `params`
beside vin and vout, and on the card as `iq_min` / `iq_typ` / `iq_max`, with the conditions its
table row gives and the footnote the row points to. `fix` entries on a card override what was read,
one figure at a time, in the configured unit:

    fix:
      - iq_typ = 5
      - iq_max = 7.5
      - iq_note = VOUT side; the table row did not extract

    autonotes values            apply the definitions to the whole vault, from the sidecars
    autonotes values --dry-run  show what they find; write nothing

No PDF is read, so this takes seconds. `ingest` does it by itself when the definitions change.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from autonotes import config, vaultpath

BUILTIN = ("vin", "vout", "iout", "fsw", "vstart")
FIELDS = {"key": str, "unit": str, "rows": list, "not": list, "text": list, "topology": list,
          "product_type": list, "pick": str}
TEXT_PAGES = (1, 2, 3)
SUBVALUES = ("min", "typ", "max")
FORMAT = 2                                 # raise when stored entries gain or change a field

_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "M": 1e6, "G": 1e9}
_BASES = ("Hz", "Ω", "V", "A", "W", "s", "F", "H", "J")


# ── units ────────────────────────────────────────────────────────────────────
def split_unit(unit):
    """'µA' -> (1e-6, 'A'); a unit with no known base ('%', '°C') -> (1.0, itself)."""
    u = re.sub(r"\s+", "", str(unit or "")).replace("µ", "u").replace("μ", "u")
    u = re.sub(r"(?i)ohms?$", "Ω", u.replace("Ω", "Ω"))
    u = re.sub(r"(?i)hz$", "Hz", u)
    for base in _BASES:
        prefix = u[: -len(base)]
        prefix = "k" if prefix == "K" else prefix
        if u.endswith(base) and prefix in _PREFIX:
            return _PREFIX[prefix], base
    return 1.0, u


def convert(value, unit, to):
    """`value` in the unit `to`, or None when the two do not measure the same thing."""
    if value is None:
        return None
    (a, base_a), (b, base_b) = split_unit(unit), split_unit(to)
    return float(f"{value * a / b:.6g}") if base_a and base_a == base_b else None


# ── definitions ──────────────────────────────────────────────────────────────
def squash(s):
    return re.sub(r"[\s\-‐‑–_]+", "", str(s or "").lower())


def _problem(d, seen):
    """Why a definition cannot be used, or None."""
    if not isinstance(d, dict):
        return "expected a [[params]] table"
    key = d.get("key")
    if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
        return "`key` must be lower-case letters, digits and _"
    if key in BUILTIN:
        return "a built-in value has this name"
    if key in seen:
        return "defined twice; the first is used"
    from autonotes import cards, corrections
    if key in corrections.FIELDS or set(card_names(key)) & set(cards.OWNED):
        return "the cards already use this name"
    if any(key in card_names(k) or k in card_names(key) for k in seen):
        return "clashes with the min, typ, max or note of another value"
    for name, value in d.items():
        kind = FIELDS.get(name)
        if kind is None:
            return f"unknown setting `{name}` (one of {', '.join(FIELDS)})"
        if not isinstance(value, kind) or (kind is list and not all(isinstance(v, str) and v.strip() for v in value)):
            return f"`{name}` must be {'a list of text' if kind is list else 'text'}"
    if not d.get("unit", "").strip():
        return "`unit` is missing"
    if not d.get("rows") and not d.get("text"):
        return "needs `rows` or `text`"
    if d.get("pick", "max") not in ("max", "min"):
        return '`pick` must be "max" or "min"'
    if any(t.count("{value}") != 1 for t in d.get("text", [])):
        return "each `text` needs {value} once, where the number stands"
    if not all(squash(p) for p in [*d.get("rows", []), *d.get("not", [])]):
        return "`rows` and `not` need words in them"
    return None


def definitions(settings):
    """-> ([definition], [problem, ...]); an unusable one is reported and left out."""
    good, problems = [], []
    raw = settings.get("params") or []
    if not isinstance(raw, list):
        return [], ["[[params]] must be a list of tables"]
    for d in raw:
        why = _problem(d, {g["key"] for g in good})
        if why:
            problems.append(f"[[params]] {d.get('key', '?') if isinstance(d, dict) else d}: {why}")
        else:
            good.append(d)
    return good, problems


def revision(defs):
    return hashlib.sha256(json.dumps([FORMAT, defs], sort_keys=True).encode()).hexdigest()[:16] if defs else ""


def card_names(key):
    return [f"{key}_min", f"{key}_typ", f"{key}_max", f"{key}_note", f"confidence_{key}"]


# ── reading ──────────────────────────────────────────────────────────────────
def _wanted(d, document):
    return ((not d.get("topology") or document.get("topology_class") in d["topology"])
            and (not d.get("product_type") or document.get("product_type") in d["product_type"]))


def conditions(r):
    """The row's test conditions, unless the reader only repeated the parameter there."""
    text = " ".join(str(r.get("conditions") or "").split())
    return text if text and squash(text) != squash(r.get("parameter")) else None


def _top(r):
    """The figure a row is compared by: its limit where it has one, else its typical."""
    return next((r[k] for k in ("max", "typ", "min") if r[k] is not None), None)


_REF = re.compile(r"\bnotes?\s*(\d{1,2})\b|\((\d{1,2})\)", re.I)


def footnote(row, pages):
    """The text of the footnotes a table row points to ("Note 3", "(1)"), from its page or the next."""
    out = []
    for m in _REF.finditer(f"{row.get('parameter') or ''} {row.get('conditions') or ''}"):
        n = m.group(1) or m.group(2)
        start = re.compile(rf"^[-\s]*(?:notes?\s*{n}\s*[:.)]?|\(\s*{n}\s*\)|{n}\s*[:)]|{n}\.(?=\s+[A-Za-z]))\s+(.{{8,}})", re.I)
        for page in (row.get("page") or 0, (row.get("page") or 0) + 1):
            lines = (pages.get(page) or "").splitlines()
            at = next((i for i, line in enumerate(lines) if start.match(line)), None)
            if at is None:
                continue
            text = start.match(lines[at]).group(1).strip()
            for line in lines[at + 1:at + 3]:             # a wrapped footnote, up to its full stop
                if text.endswith(".") or not re.match(r"\s*[a-z(]", line) or re.match(r"\s*\(\d", line):
                    break
                text += " " + line.strip()
            if text not in out:
                out.append(text[:400])
            break
    return " ".join(out) or None


def corrected(entry, key, unit, fixes):
    """`entry` (or a new one) with the card's `fix` figures and note put in; None if there is
    neither. A bare `iq = 5` is the maximum."""
    fixes = fixes or {}
    given = {k: fixes[f"{key}_{k}"] for k in SUBVALUES if f"{key}_{k}" in fixes}
    if key in fixes:
        given.setdefault("max", fixes[key])
    note = fixes.get(f"{key}_note")
    if entry is None and not given:                    # a note alone has no value to describe
        return None
    entry = entry or {"key": key, "min": None, "typ": None, "max": None, "unit": unit, "readings": [],
                      "disagreement": None, "flags": [], "page": None, "conditions": None, "note": None,
                      "confidence": "none", "contested": False}
    if given:
        entry.update(given)
        known = {k: v for k, v in entry.items() if k in given}
        for i, k in enumerate(SUBVALUES):              # a figure read earlier cannot contradict them
            if k not in given and entry[k] is not None and any(
                    (v < entry[k]) if SUBVALUES.index(g) > i else (v > entry[k]) for g, v in known.items()):
                entry[k] = None
        entry["readings"] = entry["readings"] + [
            {"source": "card", "extractor": None, "page": None, "conditions": None,
             **{k: given.get(k) for k in SUBVALUES}}]
        if all(entry[k] is None or k in given for k in SUBVALUES):
            entry["confidence"] = "high"               # every figure shown is the person's
            entry["flags"] = []
    if note:
        entry["note"] = note
    return entry


def _from_rows(d, rows, pages):
    want, avoid = [squash(p) for p in d.get("rows", [])], [squash(p) for p in d.get("not", [])]
    out = []
    for r in rows or []:
        name = squash(r.get("parameter"))
        blob = name + squash(r.get("conditions"))
        if not any(w in name for w in want) or any(a in blob for a in avoid):
            continue
        got = {k: convert(r.get(k), r.get("unit"), d["unit"]) for k in ("min", "typ", "max")}
        if _top(got) is not None:
            out.append({**got, "page": r.get("page"), "extractor": r.get("extractor"),
                        "confidence": r.get("confidence"), "conditions": conditions(r),
                        "note": footnote(r, pages)})
    return out


def _from_text(d, pages):
    number = r"(\d+(?:\.\d+)?)\s*-?\s*([pnuµμmkKMG]?(?:Hz|Ω|Ω|[VAWsFHJ])\b|%|°C)"
    for n in TEXT_PAGES:
        text = " ".join((pages.get(n) or "").split())
        for wording in d.get("text", []):
            before, after = (re.sub(r"[\s-]+", r"[\\s-]+", re.escape(p.strip()).replace(r"\ ", " ").replace(r"\-", "-"))
                             for p in wording.split("{value}"))
            m = re.search((f"(?i:{before})" + r"\s*:?\s*" if before else "") + number
                          + (r"\s*" + f"(?i:{after})" if after else ""), text)
            value = convert(float(m.group(1)), m.group(2), d["unit"]) if m else None
            if value is not None:
                return {"value": value, "page": n}
    return None


def read(d, document, rows, pages):
    """One definition's `params` entry for one document, or None when it states no such value."""
    entry = _stated(d, rows, pages) \
        if document.get("doc_type") == "datasheet" and _wanted(d, document) else None
    entry = corrected(entry, d["key"], d["unit"], document.get("corrections"))
    return {**entry, "defined": "vault"} if entry else None


def _stated(d, rows, pages):
    """What the datasheet itself says."""
    found, text = _from_rows(d, rows, pages), _from_text(d, pages)
    readings = [{"source": "table", "extractor": r["extractor"], "page": r["page"],
                 "conditions": r["conditions"], **{k: r[k] for k in SUBVALUES}} for r in found]
    if text:
        readings.append({"source": "prose", "extractor": None, "page": text["page"], "conditions": None,
                         "min": None, "typ": text["value"], "max": None})
    flags, best = [], {}
    if found:
        best = (min if d.get("pick") == "min" else max)(found, key=_top)
        lo, typ, hi, page = best["min"], best["typ"], best["max"], best["page"]
        confidence = "low" if best["confidence"] == "low" else "medium"
        if text and text["value"] in (lo, typ, hi):
            confidence = "high"
        elif len({_top(r) for r in found}) > 1:       # conditions or modes differ: one of several
            confidence, flags = "low", [f"{d['key']}_several_rows"]
    elif text:
        lo, typ, hi, page, confidence = None, text["value"], None, text["page"], "medium"
    else:
        return None
    return {"key": d["key"], "min": lo, "typ": typ, "max": hi, "unit": d["unit"],
            "conditions": best.get("conditions"), "note": best.get("note"),
            "readings": readings, "disagreement": None, "flags": flags, "page": page,
            "confidence": confidence, "contested": False}


def apply(data, pages, defs):
    """Replace the vault-defined entries in a `.data.json`. -> whether anything changed."""
    before = data.get("params", [])
    entries = [e for e in (read(d, data["document"], data.get("spec_rows"), pages) for d in defs) if e]
    data["params"] = [p for p in before if p.get("defined") != "vault"] + entries
    return data["params"] != before


# ── the whole vault ──────────────────────────────────────────────────────────
def _needs_pages(data, defs):
    """Reading a document's text is the slow part: only for `text` wordings and footnotes."""
    return any(d.get("text") for d in defs) or any(
        _REF.search(f"{r.get('parameter') or ''} {r.get('conditions') or ''}") for r in data.get("spec_rows") or [])


def update(root: Path, defs, dry=False):
    """Apply the definitions to every document from its sidecars. -> {doc: [entries]} it holds
    now, and the documents whose data changed."""
    from autonotes import build_db
    have, changed = {}, []
    for f in sorted(root.rglob("*.data.json")):
        stem = f.name[: -len(".data.json")]
        data = json.loads(f.read_text(encoding="utf-8"))
        text = f.with_name(stem + vaultpath.TEXT_SUFFIX)
        pages = dict(build_db.split_pages(text.read_text(encoding="utf-8"))) \
            if text.exists() and _needs_pages(data, defs) else {}
        differs = apply(data, pages, defs)
        mine = [p for p in data["params"] if p.get("defined") == "vault"]
        if mine:
            have[stem] = mine
        if differs:
            changed.append(stem)
            if not dry:
                vaultpath.write_text(f, json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    return have, changed


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--vault", help="AutoNotes vault (see vaultpath.py)")
    ap.add_argument("--dry-run", action="store_true", help="show what is found; write nothing")
    args = ap.parse_args()
    root = vaultpath.root_of(vaultpath.find_vault(args.vault))
    defs, problems = definitions(config.vault(root))
    for p in problems:
        print(f"not used: {p}")
    have, changed = update(root, defs, args.dry_run)
    for d in defs:
        hits = {doc: e for doc, es in have.items() for e in es if e["key"] == d["key"]}
        print(f"{d['key']} ({d['unit']}): {len(hits)} document(s)")
        if args.dry_run:
            for doc, e in hits.items():
                shown = " / ".join("—" if e[k] is None else f"{e[k]:g}" for k in ("min", "typ", "max"))
                print(f"  {doc:<44} {shown:<24} {e['confidence']:<7} p{e['page'] or '—':<4} "
                      f"{(e['conditions'] or '')[:60]}".rstrip())
    print(f"{len(changed)} document(s) {'would change' if args.dry_run else 'changed'}")
    if changed and not args.dry_run:
        from autonotes import build_db, cards
        cards.write(root, only=set(changed))
        docs, _ = build_db.build(root, root / "autonotes.sqlite")
        print(f"cards and database updated ({docs} documents)")


if __name__ == "__main__":
    main()
