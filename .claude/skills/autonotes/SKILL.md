---
name: autonotes
description: How to run the autonotes scripts in this repo to pull structured data — device info, register maps, electrical characteristics, pinouts — out of a PDF datasheet. Use whenever a task needs facts (pin functions, register addresses, elec specs) sourced from a datasheet PDF rather than guessed from memory.
---

# autonotes

Full detail lives in `README.md` and `docs/` in this repo: the vault pipeline (`autonotes
ingest`) and the reader measurements. This skill is the short version: which command to reach
for, and the one real gap to know about before trusting pin output.

## Setup (once per machine)

```bash
python -m venv .venv && .venv/bin/pip install -e .     # add '[docling]' for the full pipeline
.venv/bin/autonotes doctor                              # what's installed
```

`pdftotext` (poppler) must also be on PATH for `autonotes textspec`; it ships with Git for Windows
in `mingw64/bin`. No vault is needed for plain extraction; that's only for the pipeline.

Point a command at the PDF's path directly, or drop it into `input/datasheets/` and run
`autonotes parse --all`. Caches go to the cache directory `autonotes doctor` prints (`output/` in
this checkout).

## Which command for which question

| Question | Command |
|---|---|
| Device info / Vin-Vout / interfaces (small analog/power ICs) | `autonotes parse datasheet.pdf` |
| I²C register map with bit fields | `autonotes parse datasheet.pdf --registers-only` |
| A claim made in prose ("up to 36 V input") | `autonotes textspec datasheet.pdf` |
| Anything in a **huge** doc (MCU datasheet, vendor TRM, 50+ pages) | `autonotes trm ...` |
| A document already in the vault | its `<doc>.text.md` (grep; `=== PAGE n ===` markers) and `<doc>.data.json` |

For an MCU datasheet (this is the common case for board bring-up), always start with `trm`:

```bash
autonotes trm index input/manuals/PART.pdf              # one-off, builds <cache>/PART/text.txt
autonotes trm toc   input/manuals/PART.pdf --filter pin  # find the pinout chapter/page
autonotes trm find  input/manuals/PART.pdf "Pin Definition|Pinout" -C 2
```

## Pin lists: read the real table, don't trust `autonotes trm pins` blind

`autonotes trm pins` is built for **single-column index→signal tables** (e.g. Rockchip's IOMUX
list: `12  SPI0_CLK`, one pair per row). It matches on a bare `\d+\s+[A-Z_]+` regex and picks
the densest page(s).

**It silently mis-parses multi-package pin tables** — the kind WCH, ST, etc. print where one
row is a *signal* and there are 5 separate pin-number columns (one per package variant:
QFN20 / LQFP32 / QFN32 / LQFP48 / ...). The regex has no idea which number belongs to which
package column, so it grabs whichever digit run comes first per line and reports it as if it
were a single sequential index. Confirmed on `CH32V203DS0.PDF`: it produced entries like pin 17
mapped to two different signals, and dropped NRST/OSC_IN/OSC_OUT/VDDA entirely (they're marked
`-` in the columns nearest to whichever page it anchored on).

**What actually works for that case: pull the table with pdfplumber directly, and prefer the
physical pinout *diagram* over the multi-package table when both exist.**

```python
import pdfplumber
with pdfplumber.open("input/manuals/PART.pdf") as pdf:
    page = pdf.pages[N]                 # 0-indexed; toc/find above give 1-indexed page numbers
    tables = page.extract_tables()
    for t in tables:
        print(len(t), len(t[0]))        # sanity-check row/col count before trusting it
```

Two gotchas found doing this on CH32V203:

1. **Rotated column headers extract reversed.** A vertically-printed header like `QFN20`
   comes back as the literal string `02NFQ`. Decode by eyeballing `header[::-1]`, don't assume
   column order from position alone — print the header row first.
2. **When a datasheet gives both a physical pin-diagram (words positioned on a package outline)
   and a pooled multi-package pin-definition table, the diagram is the more trustworthy source
   for one specific orderable part.** The pooled table exists to cover a whole family in one
   grid and is more prone to the vendor's own transcription slips (this is the same class of
   issue the main README documents for TI parts under "vendor prose cross-references can be
   wrong"). Get the diagram's page with `page.extract_words()`, cluster by `top` (y-position)
   into rows, and read pin number / label pairs directly — it's plain text even though it's
   laid out as a picture, unless the PDF rasterized it (check word count > 0 first).

Cross-reference the two: the diagram gives you the authoritative pin-number → label mapping
for your exact part; the pooled table (matched by base signal name, e.g. `PA0`) fills in the
full alternate-function / remap-function detail that the diagram abbreviates.

## Worked example

`CH32V203F8U6` (QFN20) pin list was built this way — table pages found via
`autonotes trm find ... "Pin Definition"`, diagram located on the same page as the part number
(`autonotes trm find ... "F8U6"`), then extracted per the method above. Output:
`<cache>/CH32V203DS0/ch32v203f8u6_pins.json`.
