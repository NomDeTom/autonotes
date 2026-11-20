"""
relations.py — link application notes, manuals, errata and papers to the parts they concern.

    dsvault link [--vault PATH]

Targets are the datasheets already in the library, known by their part numbers (card `part`,
`document.parts`, and the part at the start of the file name). A document is linked to a part:

  confirmed   `relates_to`             the part is in the document's file name or title, or the
                                       text mentions it on MIN_PAGES pages or more
  suggested   `relates_to_suggested`   the text mentions it on fewer pages
  by a person                          card properties `related_confirmed` / `related_rejected`
                                       (lists of card links or part numbers) always win

Each link records its evidence. The result goes into each source document's `.data.json`
(`document.relates_to`, `document.relates_to_suggested`); cards show it as `related`. The
reverse direction — documents about a part — is a query on the datasheet's card, not a copy.
"""
import argparse
import json
import re
from pathlib import Path

from datasheet_vault import doctypes, vaultpath
from datasheet_vault.enrichment import norm

MIN_PAGES = 3
SOURCE_TYPES = tuple(t for t in doctypes.TYPES if t != "datasheet")
_PART = re.compile(r"^(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{4,}$")
_PAGE = re.compile(r"^=== PAGE (\d+) ===$", re.M)
_LINK = re.compile(r"\[\[([^\]|#]+)")


def _part_tokens(s: str):
    """Plausible part numbers in a string: letters and digits, at least 4 characters."""
    for tok in re.split(r"[\s/,;_()]+|-(?=[A-Za-z]{2})", s or ""):
        tok = tok.strip(".-")
        if _PART.match(tok):
            yield tok


def _read_json(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def documents(root: Path):
    """(data.json path, data) for every document with a data sidecar, Library and Papers."""
    for f in sorted([*(root / "Library").glob("*/*.data.json"),
                     *(root / "Papers").glob("**/*.data.json")]):
        d = _read_json(f)
        if d and "document" in d:
            yield f, d


def library_parts(root: Path, docs) -> dict:
    """norm(part) -> (card stem, part as written). A part claimed by two datasheets keeps the
    first; its other datasheets are still reachable through their own parts."""
    parts = {}
    for f, d in docs:
        doc = d["document"]
        if doc.get("doc_type") != "datasheet" or doc.get("file", "").startswith(("SUPERSEDED - ", "DUPLICATE - ")):
            continue
        stem = f.name[: -len(".data.json")]
        names = [*(doc.get("parts") or []), str(_card_props(f, stem).get("part") or "")]
        head = next(_part_tokens(stem.split("_")[0]), None) or next(_part_tokens(stem), None)
        for n in [*names, head]:
            for tok in _part_tokens(n or ""):
                parts.setdefault(norm(tok), (stem, tok))
    return parts


def _pages(text: str):
    out, cur = {}, None
    pos = 0
    for m in _PAGE.finditer(text):
        if cur is not None:
            out[cur] = text[pos:m.start()]
        cur, pos = int(m.group(1)), m.end()
    if cur is not None:
        out[cur] = text[pos:]
    return out or {1: text}


def _person(card: dict, key: str, parts: dict):
    """A card list property -> set of card stems (from [[links]] or part numbers)."""
    raw = card.get(key) or []
    if isinstance(raw, str):
        raw = [raw]
    out = set()
    for item in raw:
        m = _LINK.search(str(item))
        if m:
            out.add(m.group(1).strip())
        elif norm(str(item)) in parts:
            out.add(parts[norm(str(item))][0])
    return out


def links_for(f: Path, d: dict, parts: dict, matcher):
    doc = d["document"]
    stem = f.name[: -len(".data.json")]
    card = _card_props(f, stem)
    title = " ".join(filter(None, [doc.get("title"), (doc.get("paper") or {}).get("title")]))
    name_keys, title_keys = norm(Path(doc.get("original_name") or "").stem + " " + stem), norm(title)
    text_f = f.with_name(stem + vaultpath.TEXT_SUFFIX)
    pages = _pages(text_f.read_text(encoding="utf-8")) if text_f.exists() else {}
    hits = {}                                            # card stem -> {part, pages, n}
    for p, body in pages.items():
        for m in matcher.finditer(body):
            key = norm(m.group(0))
            if key in parts:
                target, label = parts[key]
                h = hits.setdefault(target, {"part": label, "pages": set(), "n": 0})
                h["pages"].add(p)
                h["n"] += 1
    confirmed, suggested = {}, {}
    for key, (target, label) in parts.items():
        if target == stem:
            continue
        where = "file name" if key in name_keys else ("title" if key and key in title_keys else None)
        if where and target not in confirmed:
            confirmed[target] = {"doc": target, "part": label, "evidence": where}
    for target, h in hits.items():
        if target == stem or target in confirmed:
            continue
        pg = sorted(h["pages"])
        ev = f"{h['n']} mention(s) on page(s) {', '.join(map(str, pg[:8]))}{' …' if len(pg) > 8 else ''}"
        entry = {"doc": target, "part": h["part"], "evidence": ev}
        (confirmed if len(pg) >= MIN_PAGES else suggested)[target] = entry
    for target in _person(card, "related_confirmed", parts):
        suggested.pop(target, None)
        confirmed.setdefault(target, {"doc": target, "part": None, "evidence": "confirmed by a person"})
        confirmed[target]["evidence"] = "confirmed by a person"
    for target in _person(card, "related_rejected", parts):
        confirmed.pop(target, None)
        suggested.pop(target, None)
    order = lambda m: sorted(m.values(), key=lambda e: e["doc"].lower())
    return order(confirmed), order(suggested)


def _card_props(f: Path, stem: str) -> dict:
    from datasheet_vault.cards import card_path
    from datasheet_vault.sidecars import read_frontmatter
    return read_frontmatter(card_path(f, _read_json(f) or {}))


def link(root: Path) -> list:
    """Update relates_to in every source document; -> the data files that changed."""
    docs = list(documents(root))
    parts = library_parts(root, docs)
    if not parts:
        return []
    alternatives = sorted({label for _, label in parts.values()}, key=len, reverse=True)
    matcher = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, alternatives)) + r")(?![A-Za-z0-9])",
                         re.I)
    changed = []
    for f, d in docs:
        doc = d["document"]
        if doc.get("doc_type") not in SOURCE_TYPES:
            continue
        confirmed, suggested = links_for(f, d, parts, matcher)
        if doc.get("relates_to", []) == confirmed and doc.get("relates_to_suggested", []) == suggested:
            continue
        doc["relates_to"], doc["relates_to_suggested"] = confirmed, suggested
        vaultpath.write_text(f, json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")
        changed.append(f)
    return changed


def main():
    ap = argparse.ArgumentParser(prog="dsvault link", description=__doc__.split("\n\n")[0])
    ap.add_argument("--vault")
    args = ap.parse_args()
    root = vaultpath.root_of(vaultpath.find_vault(args.vault))
    changed = link(root)
    print(f"{len(changed)} document(s) with new or changed links")
    for f in changed:
        d = json.loads(f.read_text(encoding="utf-8"))["document"]
        print(f"  {f.name[: -len('.data.json')]}: {len(d['relates_to'])} linked, "
              f"{len(d['relates_to_suggested'])} suggested")


if __name__ == "__main__":
    main()
