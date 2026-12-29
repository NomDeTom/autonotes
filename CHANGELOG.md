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
- `vstart`: the start-up voltage of boost and buck-boost converters, read from the spec table or
  feature list, in the database, on the card and in the Power view.
- Key values of your own: `[[params]]` in `autonotes.toml` names a value, its unit and the wordings to
  look for; `autonotes values` applies it to the library, and `ingest` does when it changes.
- Key values carry the conditions and footnote of the table row they came from; `fix` sets `_min`, `_typ`,
  `_max` and `_note` separately.
- Properties a person adds to a card are in the database, as `card_properties`.
- Docling conversion keeps to the machine's memory: one converter at a time, started only when there
  is room, replaced when it has grown too big, and retried on fewer pages when it was killed. The
  systemd services have a memory cap as a backstop.
- A PDF held for review can be filed as an old version: change its `REVIEW - ` prefix to
  `SUPERSEDED - ` and the next pass files it, linked to the current one.
- Test suite on synthetic PDFs; CI on Python 3.11–3.13.
