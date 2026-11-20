# Repository layout

```
pyproject.toml           package metadata, extras ([docling], [ocr]), the dsvault command
src/datasheet_vault/
  cli.py                 dsvault: init, doctor, config, rebuild, and one command per step below
  config.py              machine and vault settings (see Configuration)
  readers.py             reader registry: what each produces, cost, install, availability
  doctypes.py            document types: detection, and what each type gets
  relations.py           dsvault link: documents linked to the parts they concern
  ingest.py              dsvault ingest: the whole pipeline for the inbox (systemd runs this)
  file_pdfs.py           dsvault file: plan / apply / undo / check
  docling_extract.py     dsvault extract: Docling conversion, chunked, resumable, content-addressed cache
  sidecars.py            dsvault sidecars: .text.txt + .data.json
  cards.py               dsvault cards: Obsidian cards
  build_db.py            dsvault db: autonotes.sqlite
  verify_library.py      dsvault verify: checks
  migrate_layout.py      dsvault migrate: folder-per-category → Library layout
  enrichment.py          vendor tables → readings; adapter interface, plugin discovery, TI adapter; ti_overrides.json
  fuse.py                page-1 / ROC / prose voting, anomaly flags
  classify.py            product type, topology, manufacturer
  corrections.py         hand corrections from a card's `fix` list
  papers.py              dsvault papers: research papers (on extractor/paper_source.py)
  trm.py                 dsvault trm: search and register addresses in long reference manuals
  vaultpath.py           vault discovery, case-safe paths, LF writes
  parse.py, textspec.py  dsvault parse: pdfplumber / pdftotext fallback readers
  xlsx_to_csv.py         read .xlsx without openpyxl
  views/                 Obsidian Bases view templates (dsvault init copies them)
  extractor/
    docling_tables.py      Docling grids → typed rows
    docling_registers.py   register maps from Docling
    docling_device_info.py page-1 facts from Docling (same rules as device_info.py)
    docling_prose.py       prose claims from Docling text (textspec.scan)
    paper_source.py        paper metadata and text (Docling; pypdfium2 fallback)
    device_info.py, elec_chars.py, i2c_registers.py, generic.py   pdfplumber readers (fallback)
    textindex.py           trm's page-indexed text cache
eval/                    measurement on your own library, run from a checkout:
  compare_readers.py       Docling against pdfplumber / pdftotext
  tune_docling.py, benchmark.json   Docling settings scored against known-answer pages
  compare_variant.py       a Docling variant against the production cache, whole documents
  table_audit.py           tables whose text-layer content Docling's table model dropped
tools/                   dev scripts, not part of the pipeline:
  dump_page.py             every text line and table header on one page (pdfplumber)
  spec_regex.py            run extractor/device_info.py's spec regexes against a PDF
  lr11xx_sensitivity.py, sx1276_sensitivity.py   one-off LoRa sensitivity tables → markdown
systemd/                 unit templates, install.sh, ingest.env.example
wsl/pdftotext            WSL shim around Windows poppler
.claude/skills/          agent skills: datasheet-parser (which tool for which question),
                         paper-importer (reading a paper into a vault note)
```

**Legacy**, kept for vaults still on the twin-note layout and not part of the pipeline above: `twin_notes.py`, whose `--cache-only` parse driver is the pdfplumber fallback. `input/datasheets/` is the default folder for `dsvault parse --all`.
