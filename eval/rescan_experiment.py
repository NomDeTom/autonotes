#!/usr/bin/env python
"""
rescan_experiment.py — re-read damaged tables with other settings and score each reading.

    python eval/rescan_experiment.py cases.tsv [--variants base,nocellmatch,scale2,pdfplumber]

cases.tsv: pdf, page, bbox ("x0,y0,x1,y1", top-left origin), as table_audit.py writes them.
For each case and Docling variant the page is converted alone into its own tagged cache
(<cache>/docling/<sha16>-exp-<variant>/, never the real one). `base` is today's settings on the
single page — the control, since the production cache converted 20-page chunks. `pdfplumber`
reads the table area with pdfplumber, no Docling.

Score, per case and reading, over the table's area on the page (the audit's measure):
    lost   letters/digits of the text layer inside the area that are in no cell
    rows   rows of the tables overlapping the area
A reading is better than production if it loses fewer characters with at least as many rows.
"""
import argparse
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))
import pdfplumber  # noqa: E402

import table_audit as ta  # noqa: E402
from datasheet_vault import config  # noqa: E402

VARIANTS = {
    "base": None,
    "nocellmatch": {"do_cell_matching": False},
    "scale2": {"images_scale": 2.0},
}


def overlap(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return ix * iy / area if area > 0 else 0


def layer_chars(pdf, page, box, pad=1.0):
    with pdfplumber.open(pdf) as doc:
        pg = doc.pages[page - 1]
        words = pg.dedupe_chars().extract_words(keep_blank_chars=False, use_text_flow=False)
    inside = [w["text"] for w in words if not ta._CID.search(w["text"])
              and box[0] - pad <= (w["x0"] + w["x1"]) / 2 <= box[2] + pad
              and box[1] - pad <= (w["top"] + w["bottom"]) / 2 <= box[3] + pad]
    return ta.chars(" ".join(inside))


def score_docling(cache, page, box, layer):
    tables = [t for t in ta.tables_by_page(cache).get(page, []) if overlap(box, t[1]) > 0.3
              or overlap(t[1], box) > 0.3]
    cells = ta.chars(" ".join(t[2] for t in tables))
    lost = sum((layer - cells).values())
    return lost, sum(t[3] for t in tables), ", ".join(f"{t[3]}x{t[4]}" for t in tables) or "no table"


def score_pdfplumber(pdf, page, box, layer):
    with pdfplumber.open(pdf) as doc:
        crop = doc.pages[page - 1].dedupe_chars().crop(box)
        tables = crop.extract_tables() or []
    text = " ".join(c or "" for t in tables for row in t for c in row)
    lost = sum((layer - ta.chars(text)).values())
    return lost, sum(len(t) for t in tables), ", ".join(f"{len(t)}x{len(t[0]) if t else 0}" for t in tables) or "no table"


def convert(pdf, page, variant, log):
    cmd = [sys.executable, "-m", "datasheet_vault.docling_extract", str(pdf), "--pages", f"{page}-{page}",
           "--chunk", "1", "--cache-tag", f"exp-{variant}", "--chunks-per-process", "0"]
    if VARIANTS[variant]:
        cmd += ["--variant", json.dumps(VARIANTS[variant])]
    env = dict(os.environ, HF_HUB_OFFLINE=os.environ.get("HF_HUB_OFFLINE", "1"),
               TMPDIR=os.environ.get("TMPDIR", "/var/tmp"), PYTHONWARNINGS="ignore",
               PYTHONPATH=os.pathsep.join(p for p in (str(HERE.parent / "src"), os.environ.get("PYTHONPATH")) if p))
    log.write(f"$ {' '.join(cmd)}\n")
    log.flush()
    return subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env).returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cases", type=Path)
    ap.add_argument("--variants", default="base,nocellmatch,scale2,pdfplumber")
    ap.add_argument("--log", type=Path, default=Path("/var/tmp/dp-logs/rescan-experiment.log"))
    args = ap.parse_args()
    cases = list(csv.DictReader(args.cases.open(encoding="utf-8"), delimiter="\t"))
    variants = args.variants.split(",")
    out = []
    with args.log.open("a", encoding="utf-8") as log:
        for c in cases:
            pdf, page = Path(c["pdf"]), int(c["page"])
            box = tuple(float(v) for v in c["bbox"].split(","))
            layer = layer_chars(pdf, page, box)
            sha = ta.sha16(pdf)
            prod = score_docling(config.cache_dir() / "docling" / sha, page, box, layer)
            res = {"production": prod}
            for v in variants:
                if v == "pdfplumber":
                    res[v] = score_pdfplumber(pdf, page, box, layer)
                    continue
                cache = config.cache_dir() / "docling" / f"{sha}-exp-{v}"
                if not (cache / f"p{page:04d}-{page:04d}.json").exists():
                    rc = convert(pdf, page, v, log)
                    if rc:
                        res[v] = (None, 0, f"conversion failed ({rc})")
                        continue
                res[v] = score_docling(cache, page, box, layer)
            total = sum(layer.values())
            print(f"\n{pdf.stem[:30]} p{page}  ({total} text-layer characters in the table area)", flush=True)
            for name, (lost, rows, shape) in res.items():
                better = lost is not None and name != "production" and lost < prod[0] and rows >= prod[1]
                pct = f"{lost / total:5.0%}" if lost is not None and total else "  —  "
                print(f"  {name:<12} lost {lost if lost is not None else '—':>5} ({pct})  rows {rows:>3}  {shape[:40]}"
                      + ("   ← better" if better else ""), flush=True)
            out.append({"pdf": pdf.name, "page": page, "chars": total,
                        **{f"{k}_lost": v[0] for k, v in res.items()}, **{f"{k}_rows": v[1] for k, v in res.items()}})
    tsv = args.log.with_suffix(".tsv")
    with tsv.open("w", encoding="utf-8") as f:
        cols = list(out[0])
        f.write("\t".join(cols) + "\n")
        for r in out:
            f.write("\t".join(str(r[k]) for k in cols) + "\n")
    print(f"\nscores: {tsv}")


if __name__ == "__main__":
    main()
