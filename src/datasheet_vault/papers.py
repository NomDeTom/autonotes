#!/usr/bin/env python
"""Research papers: inventory, page-marked text cache, outline, skeleton note, page render.

    papers.py inventory [DIR|PDF...]        one block per PDF: pages, backend, DOI/arXiv, title
    papers.py extract   [DIR|PDF...] [-o DIR]  full text; default output/<stem>/text.txt
                                            (no paths = everything in input/papers/)
    papers.py outline   PDF                 section headings with page numbers
    papers.py skeleton  PDF [-o note.md]    note header + abstract + outline, ready for the reading pass
    papers.py render    PDF PAGE [-o png]   rasterise one page (equations, figures, scans)
    papers.py merge-notes [--apply | --undo JOURNAL]
                                            move separate reading notes (Papers/<slug>.md) under
                                            `## Notes` of the paper's card (Papers/attachments/<slug>.md)

The sibling of trm.py for two-column journal PDFs. It writes the same `=== PAGE n ===` markers
to the same cache path, so `trm.py find <pdf> PATTERN` works on a paper once it is extracted.

Reading is extractor/paper_source.py: Docling when docling_extract.py has converted the paper
(layout-model reading order, labelled title, headings with pages), otherwise pypdfium2 reading
each page's left half then right half. Rendering is pypdfium2. In the vault, a paper's full text
and its metadata (document.paper in .data.json) are written by sidecars.py from the same reader.
Nothing in this file interprets the paper — that is the reading pass described in
.claude/skills/paper-importer.
"""
import argparse
import re
import sys
from pathlib import Path

from datasheet_vault import config
from datasheet_vault.extractor import paper_source as ps


def pdfs(paths):
    for p in paths or [Path("input") / "papers"]:
        p = Path(p)
        if p.is_dir():
            yield from sorted(q for q in p.iterdir() if q.suffix.lower() == ".pdf")
        else:
            yield p


def cmd_inventory(a):
    for p in pdfs(a.paths):
        paper = ps.read(p)
        doi, arx = ps.ids(paper)
        layer = "text" if len(paper.text) / max(len(paper.pages), 1) > 200 else "SCANNED"
        print(f"{p.name}\n  pages={len(paper.pages)} {layer} read-by={paper.backend} "
              f"year={ps.year(paper)} doi={doi} arxiv={arx}\n  title={ps.title(paper)}")


def cmd_extract(a):
    outdir = Path(a.out) if a.out else None
    for p in pdfs(a.paths):
        paper = ps.read(p)
        # -o DIR puts <stem>.txt beside notes; the default matches trm.py's cache.
        target = (outdir / (p.stem + ".txt")) if outdir else config.cache_dir() / p.stem / "text.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(paper.text, encoding="utf-8")
        print(f"{target}  ({len(paper.pages)} pages, {paper.backend})")


def cmd_outline(a):
    for page, label, title in ps.outline(ps.read(a.pdf)):
        indent = "  " if re.fullmatch(r"[A-H]|\d+\.\d+(\.\d+)?", label or "") else ""
        print(f"{indent}{label or '':>4}  {title}  (p{page})")


def cmd_skeleton(a):
    body = ps.skeleton(ps.read(a.pdf), Path(a.pdf).name)
    if a.out:
        Path(a.out).write_text(body, encoding="utf-8")
        print(a.out)
    else:
        sys.stdout.write(body)


def cmd_render(a):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(a.pdf))
    image = doc[a.page - 1].render(scale=a.dpi / 72).to_pil()
    out = a.out or f"{Path(a.pdf).stem}-p{a.page}.png"
    image.save(out)
    print(out)


def legacy_notes(root: Path):
    """(note, card, data file) for every paper whose reading is still a separate note."""
    out = []
    for data_file in sorted((root / "Papers").glob("**/*.data.json")):
        stem = data_file.name[: -len(".data.json")]
        note, card = root / "Papers" / f"{stem}.md", data_file.with_name(stem + ".md")
        if note.exists() and note.resolve() != card.resolve():
            out.append((note, card, data_file))
    return out


def _as_notes(text: str) -> str:
    """A note's text as the Notes section of a card: its own H1 goes (the card has the title),
    headings move one level down so they sit under `## Notes`."""
    lines = text.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    lines = [("#" + ln) if re.match(r"#{1,5} ", ln) else ln for ln in lines]
    return "## Notes\n\n" + "\n".join(lines).strip() + "\n"


def _check_kept(note: str, card: str, path: Path):
    """Every non-heading line of the note must be in the card's Notes, or nothing is written."""
    notes = card[card.find("\n## Notes"):]
    lost = [ln for ln in note.splitlines()[1:] if ln.strip() and not ln.startswith("#")
            and ln not in notes]
    if lost:
        sys.exit(f"{path.name}: {len(lost)} line(s) would not survive the merge, nothing written "
                 f"for it — first: {lost[0][:80]!r}")


def cmd_merge_notes(a):
    import json
    import shutil
    import time
    from datasheet_vault import cards, vaultpath
    root = vaultpath.root_of(vaultpath.find_vault(a.vault))
    state = Path.home() / ".local" / "state" / "datasheet-vault"
    if a.undo:
        journal = json.loads(Path(a.undo).read_text(encoding="utf-8"))
        for e in journal["moves"]:
            shutil.copy2(e["backup"], e["note"])
            Path(e["card"]).unlink(missing_ok=True)
            print(f"  restored {Path(e['note']).relative_to(root)}; removed its card")
        print("run `dsvault cards` only after merging again: the card and the note share a name")
        return
    todo = legacy_notes(root)
    for note, card, _ in todo:
        print(f"  {note.relative_to(root)}  ->  {card.relative_to(root)} (under ## Notes)")
    if not todo:
        print("nothing to merge")
        return
    if not a.apply:
        print(f"{len(todo)} note(s); run again with --apply (a journal and backups make it undoable)")
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = state / f"merge-notes-{stamp}"
    backup.mkdir(parents=True)
    journal = {"vault": str(root), "moves": []}
    for note, card, data_file in todo:
        data = json.loads(data_file.read_text(encoding="utf-8"))
        pdf = data_file.with_name(data["document"]["file"])
        saved = backup / note.name
        shutil.copy2(note, saved)
        old = card.with_name(card.stem + ".card.md")          # a 0.2.0-dev generated card: no person text
        old.unlink(missing_ok=True)
        text = cards.render(card, data, pdf, old=_as_notes(note.read_text(encoding="utf-8")))
        _check_kept(note.read_text(encoding="utf-8"), text, note)
        vaultpath.write_text(card, text)
        note.unlink()
        journal["moves"].append({"note": str(note), "card": str(card), "backup": str(saved)})
        vaultpath.write_text(backup / "journal.json", json.dumps(journal, indent=1))
        print(f"  merged {note.name}")
    print(f"journal: {backup / 'journal.json'}  (undo: dsvault papers merge-notes --undo it)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("inventory"); s.add_argument("paths", nargs="*"); s.set_defaults(f=cmd_inventory)
    s = sub.add_parser("extract"); s.add_argument("paths", nargs="*"); s.add_argument("-o", "--out"); s.set_defaults(f=cmd_extract)
    s = sub.add_parser("outline"); s.add_argument("pdf"); s.set_defaults(f=cmd_outline)
    s = sub.add_parser("skeleton"); s.add_argument("pdf"); s.add_argument("-o", "--out"); s.set_defaults(f=cmd_skeleton)
    s = sub.add_parser("merge-notes"); s.add_argument("--vault"); s.add_argument("--apply", action="store_true"); s.add_argument("--undo"); s.set_defaults(f=cmd_merge_notes)
    s = sub.add_parser("render"); s.add_argument("pdf"); s.add_argument("page", type=int); s.add_argument("-o", "--out"); s.add_argument("--dpi", type=int, default=150); s.set_defaults(f=cmd_render)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
