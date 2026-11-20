# Roadmap

1. ~~**Packaging**~~ done in 0.3.0: `pyproject.toml`, the `autonotes` command, extras `[docling]` and `[ocr]`, `doctor`, `autonotes.toml`, `init`, a reader registry. Published to PyPI from a version tag (`release.yml`).
2. ~~**Enrichment inbox and document types**~~ done in 0.3.0 — vendor tables dropped into `Import files/` are recognised and applied; per-type profiles (datasheet, manual, app note, errata, paper); documents linked to the parts they concern (`relates_to`).
3. **Market data hook** — a documented format for outside scripts to supply prices and stock (JLC, LCSC) keyed by LCSC code / part number, read into the database and cards.
4. **Portability** — a cross-platform `watch` mode for Windows and macOS. Synthetic test PDFs: done in 0.3.0 (`tests/pdfgen.py`).
