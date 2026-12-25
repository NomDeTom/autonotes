#!/usr/bin/env python
"""
cards.py — write or refresh the Obsidian card beside every PDF that has a `.data.json`.

    python cards.py                 # every document
    python cards.py --only SX126

A card, `<doc>.md` beside `<doc>.pdf`, is what Obsidian Bases and Dataview query: flat
frontmatter properties generated from `<doc>.data.json`, plus a short body. Ownership is split so
regeneration never loses anything a person wrote:

  generated   the frontmatter keys in OWNED, and the body above `## Notes`
  yours       every other frontmatter key (category, tags, aliases, description, …)
              and everything from the `## Notes` heading down

A paper's card is `<slug>.md` beside its PDF in Papers/attachments/, like any other document's:
the paper's metadata and links above `## Notes`, the person's reading below it.
"""
import argparse
import json
import re
from pathlib import Path

from autonotes import corrections, keyvalues, vaultpath

NOTES = "## Notes"
ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3}
OWNED = [
    "doc_type", "part", "parts", "manufacturer", "title", "revision", "pages", "lcsc",
    "pdf", "text", "confidence", "contested", "verified_params",
    "vin_min", "vin_max", "confidence_vin", "vout_min", "vout_max", "confidence_vout",
    "vstart", "vstart_typ", "vstart_note", "confidence_vstart",
    "iout_max", "confidence_iout", "fsw_min_khz", "fsw_max_khz", "confidence_fsw",
    "spec_rows", "spec_rows_high", "registers", "flags",
    "product_type", "topology", "converts_voltage", "steps_down",
    "is_converter", "is_charger", "is_ldo", "is_power_monitor", "is_protection", "is_load_switch",
    "is_mcu", "is_rf", "is_sensor", "is_buck", "is_boost", "is_buck_boost", "is_linear",
    "ti_part", "lifecycle", "related", "related_suggested", "corrected", "generated",
]
# a datasheet's card lists the documents about its part with a live query (the reverse of their
# `related`), so it cannot go stale
ABOUT_THIS_PART = """## Documents about this part

```base
filters:
  and:
    - file.hasLink(this.file)
    - doc_type != "datasheet"
views:
  - type: table
    name: Documents about this part
    order:
      - file.name
      - doc_type
      - category
```
"""
# names the vault-defined values on this card, so their properties go when the definition does
VALUES_KEY = "vault_values"
# Properties a person owns and cards.py never writes: category, verified (list of params checked),
# verified_on, verified_note, lcsc (correction), fix (see corrections.py), original_name, tags, …
# The schema-1 cards wrote a generated boolean `verified`; that one is dropped on regeneration.
LEGACY_OWNED = {"verified": (True, False, "true", "false")}


def yaml_value(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return json.dumps(v, ensure_ascii=False)
    return json.dumps(str(v), ensure_ascii=False)


def split_card(text: str):
    """-> (frontmatter lines as {key: raw line block}, key order, notes section text)."""
    fm, order, body = {}, [], text
    m = re.match(r"---\n((?:.*?\n)??)---(?:\n|$)", text, re.S)     # may be empty: "---\n---"
    if m:
        body = text[m.end():]
        key = None
        for line in m.group(1).splitlines():
            k = re.match(r"([^\s:#][^:]*):", line)
            if k and not line.startswith((" ", "-")):
                key = k.group(1).strip()
                fm[key] = [line]
                order.append(key)
            elif key:
                fm[key].append(line)          # continuation of a multi-line property
    i = body.find("\n" + NOTES)
    notes = body[i + 1:] if i >= 0 else (body if body.startswith(NOTES) else NOTES + "\n")
    return fm, order, notes


def properties(data: dict, pdf: Path) -> dict:
    d = data["document"]
    params = {p["key"]: p for p in data.get("params", [])}
    props = {
        "doc_type": d.get("doc_type"),
        "part": (d.get("parts") or [None])[0],
        "parts": d.get("parts") or [],
        "manufacturer": d.get("manufacturer"),
        "title": d.get("title"),
        "revision": d.get("revision"),
        "pages": d.get("pages"),
        "pdf": f"[[{pdf.name}]]",
        "text": f"[[{pdf.stem}{vaultpath.TEXT_SUFFIX}]]",
    }
    for key, lo_k, hi_k in (("vin", "vin_min", "vin_max"), ("vout", "vout_min", "vout_max"),
                            ("iout", None, "iout_max"), ("fsw", "fsw_min_khz", "fsw_max_khz")):
        p = params.get(key)
        if lo_k:
            props[lo_k] = p.get("min") if p else None
        props[hi_k] = p.get("max") if p else None
        props[f"confidence_{key}"] = p.get("confidence") if p else None
    start = params.get("vstart")
    if start:                                         # only on cards whose datasheet states one
        props.update(vstart=start.get("max"), vstart_typ=start.get("typ"),
                     vstart_note=start.get("note"), confidence_vstart=start.get("confidence"))
    rated = [p["confidence"] for k, p in params.items()
             if k != "vstart" and p.get("defined") != "vault" and p.get("confidence") not in (None, "none")]
    props["confidence"] = min(rated, key=ORDER.get) if rated else "none"
    props["contested"] = sorted(k for k, p in params.items() if p.get("contested"))
    props["verified_params"] = sorted(k for k, p in params.items() if isinstance(p.get("verified"), dict))
    props["lcsc"] = (d.get("ids") or {}).get("lcsc")
    topo = d.get("topology_class") or ""
    ptype = d.get("product_type") or ""
    for t in ("converter", "charger", "ldo", "power-monitor", "protection", "load-switch",
              "mcu", "rf", "sensor"):
        props["is_" + t.replace("-", "_")] = ptype == t
    props["is_buck"] = topo in ("buck", "buck-boost")
    props["is_boost"] = topo in ("boost", "buck-boost")
    props["is_buck_boost"] = topo == "buck-boost"
    props["is_linear"] = topo == "linear"
    props["converts_voltage"] = bool(d.get("converts_voltage"))
    props["steps_down"] = bool(d.get("steps_down"))
    ti = (data.get("enrichment") or {}).get("ti_export") or {}
    props["ti_part"] = ti.get("part") or None
    props["lifecycle"] = (ti.get("values") or {}).get("lifecycle")
    rows = data.get("spec_rows", [])
    props["spec_rows"] = len(rows)
    props["spec_rows_high"] = sum(1 for r in rows if r.get("confidence") == "high")
    props["registers"] = len(data.get("registers", []))
    props["flags"] = sorted({*data.get("flags", []),
                             *(f for p in params.values() for f in p.get("flags", []))})
    props["product_type"] = ptype or None
    props["topology"] = topo or None
    if d.get("doc_type") != "datasheet":
        props["related"] = [f"[[{r['doc']}]]" for r in d.get("relates_to") or []]
        props["related_suggested"] = [f"[[{r['doc']}]]" for r in d.get("relates_to_suggested") or []]
    own = [p for p in data.get("params", []) if p.get("defined") == "vault"]
    if own:                                           # key values defined in autonotes.toml
        for p in own:
            props.update({f"{p['key']}_{k}": p[k] for k in ("min", "typ", "max", "note") if p.get(k) is not None})
            props[f"confidence_{p['key']}"] = p.get("confidence")
        props[VALUES_KEY] = [p["key"] for p in own]
    props["corrected"] = sorted(d.get("corrections") or {})
    props["generated"] = data.get("extraction", {}).get("generated")
    return props


def body(data: dict, pdf: Path) -> str:
    d = data["document"]
    title = d.get("title") or ""
    lines = [f"# {pdf.stem}" + (f" — {title}" if title else ""), "",
             f"**PDF:** [[{pdf.name}]] · **Full text:** [[{pdf.stem}{vaultpath.TEXT_SUFFIX}|text]] · "
             f"**Data:** `{pdf.stem}.data.json`", ""]
    params = data.get("params", [])
    if params:
        typ = any(p.get("typ") is not None for p in params)     # the column only where one is given
        lines += [f"| Parameter | Min |{' Typ |' if typ else ''} Max | Unit | Confidence | Sources | Page |",
                  "|---" * (8 if typ else 7) + "|"]
        for p in params:
            conf = p["confidence"]
            if p.get("contested"):
                conf += " · contested"
            if isinstance(p.get("verified"), dict):
                conf += f" · verified ({p['verified'].get('by')}, {p['verified'].get('on')})"
            srcs = sorted({r["source"] for r in p.get("readings", [])})
            lines.append(f"| {p['key']} | {_n(p.get('min'))} | "
                         + (f"{_n(p.get('typ'))} | " if typ else "") + f"{_n(p.get('max'))} | "
                         f"{p.get('unit', '')} | {conf} | {', '.join(srcs)} | "
                         f"{p.get('page') or '—'} |")
        lines.append("")
        told = [f"- **{p['key']}**: " + " — ".join(filter(None, [p.get("conditions"), p.get("note")]))
                for p in params if p.get("conditions") or p.get("note")]
        if told:
            lines += ["Conditions and notes:", "", *told, ""]
    rows = data.get("spec_rows", [])
    if rows:
        by = {}
        for r in rows:
            by[r["confidence"]] = by.get(r["confidence"], 0) + 1
        summary = ", ".join(f"{by[c]} {c}" for c in ("high", "medium", "low") if c in by)
        lines += [f"{len(rows)} spec-table rows ({summary}) and "
                  f"{len(data.get('registers', []))} registers in the data file.", ""]
    lines += _about(d)
    if d.get("doc_type") == "datasheet":
        lines += [ABOUT_THIS_PART]
    if d.get("correction_problems"):
        lines += ["> [!warning] Not applied from `fix`"] + \
                 [f"> - {p}" for p in d["correction_problems"]] + [""]
    lines += ["> [!note] Generated", "> Everything above **Notes** is rewritten by "
              "`autonotes cards`. Write below it, or add your own properties. To mark values you have "
              "checked against the PDF, add `verified: [vin, vout]` (and `verified_on`). To correct a "
              "name, type or part, add a `fix` list of `field = value` entries; to correct a link, "
              "`related_confirmed` / `related_rejected`.", ""]
    return "\n".join(lines)


def _n(v):
    return "—" if v is None else f"{v:g}"


def render(card: Path, data: dict, pdf: Path, old: str | None = None) -> str:
    if old is None:
        old = card.read_text(encoding="utf-8") if card.exists() else ""
    fm, order, notes = split_card(old)
    paper = data["document"].get("doc_type") == "paper"
    props = paper_properties(data, pdf) if paper else properties(data, pdf)
    owned = PAPER_OWNED if paper else OWNED
    if not paper:
        mine = set(_value_names(corrections.parse_frontmatter(old).get(VALUES_KEY)))
        # a property the person already had under the same name stays theirs
        new = [n for n in _value_names(props.get(VALUES_KEY)) if n in mine or n not in fm]
        owned = [*owned, *new, *sorted(mine - set(new)), VALUES_KEY]
    out = ["---"]
    for k in owned:
        if k in props:                                # related* only on non-datasheet cards
            out.append(f"{k}: {yaml_value(props.get(k))}")
    for k in order:                                   # everything the person added, verbatim
        if k in owned:
            continue
        if k in LEGACY_OWNED and fm[k][0].split(":", 1)[1].strip() in LEGACY_OWNED[k]:
            continue                                  # schema-1 generated flag, not the person's
        out += fm[k]
    out.append("---")
    text = paper_body(data, pdf, props) if paper else body(data, pdf)
    return "\n".join(out) + "\n\n" + text + "\n" + notes.rstrip() + "\n"


PAPER_OWNED = ["doc_type", "title", "authors", "year", "venue", "doi", "arxiv", "pages",
               "pdf", "text", "related", "related_suggested", "generated"]


def _value_names(keys) -> list:
    return [n for k in (keys if isinstance(keys, list) else [])
            for n in keyvalues.card_names(k)]


def user_properties(card: Path) -> dict:
    """What a person put on a card: every property cards.py does not write."""
    props = corrections.parse_frontmatter(card.read_text(encoding="utf-8"))
    written = {*OWNED, *PAPER_OWNED, VALUES_KEY, *_value_names(props.get(VALUES_KEY))}
    return {k: v for k, v in props.items() if k not in written}


def card_path(data_file: Path, data: dict | None = None) -> Path:
    return data_file.with_name(data_file.name[: -len(".data.json")] + ".md")


def paper_properties(data: dict, pdf: Path) -> dict:
    d, meta = data["document"], data["document"].get("paper") or {}
    ids = d.get("ids") or {}
    return {
        "doc_type": "paper", "title": meta.get("title") or d.get("title"),
        "authors": meta.get("authors"), "year": meta.get("year"), "venue": meta.get("venue"),
        "doi": ids.get("doi") or meta.get("doi"), "arxiv": ids.get("arxiv") or meta.get("arxiv"),
        "pages": d.get("pages"), "pdf": f"[[{pdf.name}]]", "text": f"[[{pdf.stem}{vaultpath.TEXT_SUFFIX}]]",
        "related": [f"[[{r['doc']}]]" for r in d.get("relates_to") or []],
        "related_suggested": [f"[[{r['doc']}]]" for r in d.get("relates_to_suggested") or []],
        "generated": data.get("extraction", {}).get("generated"),
    }


def paper_body(data: dict, pdf: Path, props: dict) -> str:
    lines = [f"# {props['title'] or pdf.stem}", ""]
    who = ", ".join(filter(None, [props["authors"], str(props["year"] or "") or None]))
    if who:
        lines += [who, ""]
    lines += [f"**PDF:** [[{pdf.name}]] · **Full text:** [[{pdf.stem}{vaultpath.TEXT_SUFFIX}|text]] · "
              f"**Data:** `{pdf.stem}.data.json`", ""]
    lines += _about(data["document"])
    lines += ["> [!note] Generated", "> Everything above **Notes** is rewritten by `autonotes cards`. "
              "The reading goes under Notes, which is yours; add your own properties too. To correct "
              "a link, add `related_confirmed` / `related_rejected`.", ""]
    return "\n".join(lines)


def _about(d: dict) -> list:
    links = [("", r) for r in d.get("relates_to") or []] + \
        [(" (suggested)", r) for r in d.get("relates_to_suggested") or []]
    if not links:
        return []
    return ["**About:** " + " · ".join(f"[[{r['doc']}]]{tag} — {r['evidence']}" for tag, r in links), ""]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--vault", help="AutoNotes vault (see vaultpath.py)")
    ap.add_argument("--only", default="")
    ap.add_argument("--doc", action="append", default=[], help="exact document name (repeatable)")
    args = ap.parse_args()
    root = vaultpath.root_of(vaultpath.find_vault(args.vault))
    print(f"{write(root, args.only, args.doc)} card(s) written")


def write(root: Path, substring="", only=()) -> int:
    """Render the cards of every document, or of those named in `only`."""
    n = 0
    for data_file in sorted(root.rglob("*.data.json")):
        stem = data_file.name[: -len(".data.json")]
        if substring.lower() not in stem.lower() or (only and stem not in only):
            continue
        data = json.loads(data_file.read_text(encoding="utf-8"))
        pdf = data_file.with_name(data["document"]["file"])
        if not pdf.exists():
            pdf = data_file.with_name(stem + ".pdf")
        card = card_path(data_file, data)
        legacy = root / "Papers" / card.name
        if data["document"].get("doc_type") == "paper" and legacy.exists() and legacy != card:
            print(f"skipped {stem}: its reading is still the separate note {legacy.relative_to(root)}; "
                  "run `autonotes papers merge-notes`")
            continue
        vaultpath.write_text(card, render(card, data, pdf))
        n += 1
    return n


if __name__ == "__main__":
    main()
