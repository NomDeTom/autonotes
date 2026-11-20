# autonotes

Turns electronics PDFs — datasheets, application notes, user manuals, errata, research papers — into a searchable, queryable reference library inside an [Obsidian](https://obsidian.md) vault.

Drop a PDF into the vault's `Import files/` folder and the pipeline files it, reads it, and writes beside it:

- **`<doc>.text.txt`** — the full text (plain text, so Obsidian does not index it), one `=== PAGE n ===` marker per page, so a `grep -n` hit is a page number. Tables kept as tables, figure labels included.
- **`<doc>.data.json`** — typed, database-ready data: key parameters, electrical-characteristics rows, register maps, paper metadata. Every value carries the page it came from, every reading that produced it, and a confidence level.
- **`<doc>.md`** — an Obsidian card: generated properties for Bases / Dataview, and a `## Notes` section that is yours and is never overwritten.

and rebuilds **`autonotes.sqlite`**, a derived database (values, readings, registers and a full-text index of every page) for SQL queries.

The PDF stays the authority. Everything the pipeline writes is evidence about it, labelled with where it came from.

## What it's for

A tool someone else can download, point at an Obsidian vault, and leave running:

- **Drop files in, get a library out.** PDFs placed in the vault's inbox are filed, read and turned into notes, text and data without further steps — by hand, or automatically whenever a file lands.
- **Choose the tooling you can tolerate.** Docling gives the best reading but is heavy (a ~2.2 GB install, ~2 GB RAM, seconds per page); without it the pipeline still runs on lighter readers, and every value records which reader produced it, so confidence stays honest.
- **More than datasheets.** Application notes, user manuals, errata and research papers go through the same inbox, each with the sidecars that suit it, and are linked to the parts they concern.
- **Enrichment from outside tables.** Vendor parametric exports (TI's selector today) are parsed into the same data files as extra evidence — corroborating or contesting what the PDF says, never silently overwriting it.
- **Hooks for live data.** Places where outside scripts can supply things that change — prices and stock from JLC or LCSC — keyed by the part numbers the library already holds.
- **Evidence, not answers.** Every value keeps the page it came from and every reading behind it; agreement between independent sources is corroboration, and only a person can mark a value verified.

**Where it stands:** in daily use on one library (~290 documents): the pipeline, the `autonotes` command, ingest automation (systemd), Docling / OCR reading, the enrichment inbox (TI selector exports; adapters are plugins), document types with links to the parts they concern, the papers route, and the Obsidian side. The price hook and a cross-platform watcher are planned; see [Roadmap](docs/Roadmap.md).

## Install

Python 3.11+.

```bash
pipx install autonotes                  # light readers only: pypdf text, pdfplumber tables
pipx install 'autonotes[docling]'       # + Docling (~2 GB with models) — recommended
pipx install 'autonotes[docling,ocr]'   # + RapidOCR, for PDFs without a text layer
```

`pip install` into a venv works the same way. This installs the `autonotes` command. From a checkout: `pip install -e '.[test]'`, then `pytest` runs the test suite on synthetic PDFs. On a CPU-only machine, install torch from the CPU index first, or pip fetches the GPU wheels: `pip install --index-url https://download.pytorch.org/whl/cpu torch`.

**Docling in its own venv** (keeps the ~2 GB dependency tree apart): install `docling` there, and name its interpreter as `docling_python` in the machine config (below) or `DOCLING_PYTHON`. Docling steps then run under it. For OCR in that venv, install `rapidocr` with `--no-deps` plus `onnxruntime` and `opencv-python-headless`: RapidOCR's default OpenCV is the GUI build, which needs libGL.

The first Docling run downloads ~500 MB of layout and table models to `~/.cache/huggingface`.

**Results are not guaranteed to be deterministic across installs.** Docling pins its code and the table model (TableFormer, tag `v2.3.0`), but fetches the layout model at revision `main` the first time it is needed. So two installs of the same Docling version can get different layout weights, and layout decides how tables and text come out. On one machine, runs repeat once the models are cached: keep `~/.cache/huggingface` and set `HF_HUB_OFFLINE=1`. Each conversion records its Docling version in `<cache>/docling/<sha>/manifest.json`.

**pdftotext** (optional, fallback only): `apt install poppler-utils`, `brew install poppler`, or Git for Windows' `mingw64/bin`. Under WSL without root, `wsl/pdftotext` wraps the Windows binary: `install -m 755 wsl/pdftotext ~/.local/bin/pdftotext`.

## Quick start

```bash
autonotes init ~/Notes/AutoNotes --set-default   # Library/, Import files/, Parametrics/, Views/, settings
autonotes doctor                                 # which readers are installed, and what's missing
cp ~/Downloads/*.pdf ~/Notes/AutoNotes/"Import files"/
autonotes ingest                                 # file, read, write sidecars and cards
```

Open the folder in Obsidian (or add it to an existing vault). Settings: [Configuration](docs/Configuration.md).

## Documentation

| Page | |
|---|---|
| [Readers](docs/Readers.md) | how a PDF is read: Docling first, the other readers, and the measurements behind that |
| [Configuration](docs/Configuration.md) | machine and vault settings, and how the vault is found |
| [Vault layout](docs/Vault-layout.md) | the folders the pipeline expects |
| [Running](docs/Running.md) | the ingest pass, systemd automation, and every command |
| [Evidence model](docs/Evidence-model.md) | what a value in `.data.json` means: readings, confidence, contested, verified |
| [Document types](docs/Document-types.md) | datasheet, manual, app note, errata, paper: detection and what each gets |
| [Linking](docs/Linking.md) | documents linked to the parts they concern |
| [Enrichment](docs/Enrichment.md) | vendor tables from the inbox, the adapter interface, vetted overrides |
| [Obsidian](docs/Obsidian.md) | cards, Bases views, search |
| [SQL](docs/SQL.md) | the derived database and example queries |
| [Migration](docs/Migration.md) | moving a folder-per-category vault to the Library layout |
| [Gotchas](docs/Gotchas.md) | what goes wrong with PDFs and with the machine |
| [Repository layout](docs/Repository-layout.md) | what each module is for, and what's legacy |
| [Roadmap](docs/Roadmap.md) | what's planned |

## Licence

[The Unlicense](https://unlicense.org): released into the public domain. See [LICENSE](LICENSE).

The libraries it uses keep their own licences. They are installed separately rather than shipped with this code. Docling, pdfplumber, onnxruntime and RapidOCR are MIT or Apache-2.0; pypdf and pypdfium2 are BSD or Apache-2.0; poppler's `pdftotext`, an optional fallback, is GPL and is only ever run as a separate program.
