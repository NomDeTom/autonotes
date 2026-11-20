# Changelog

## [0.3.0] — unreleased

First release as a package, `autonotes` (formerly the `datasheet-parser` scripts).

- `pip install autonotes`, with `[docling]` and `[ocr]` extras; one `autonotes` command with a
  subcommand per step, plus `init`, `doctor`, `config`, `rebuild`, `enrich`, `link`.
- Settings: machine file `~/.config/autonotes/config.toml`, vault file `<vault>/autonotes.toml`.
- Enrichment inbox: vendor parametric tables dropped into `Import files/` are stored and applied.
- Document types (datasheet, user manual, reference manual, app note, errata, paper), each with
  its own profile; research papers get cards.
- Links between documents and the parts they concern (`autonotes link`).
- Hand corrections on the card: a `fix` list of `field = value` entries, renames and supersession.
- Full-text sidecar is `<doc>.text.txt` (Obsidian no longer indexes it).
- Filing: same-text duplicates, whole-document supersession, and names that differ only in case
  are held rather than filed beside each other.
- Test suite on synthetic PDFs; CI on Python 3.11–3.13.
