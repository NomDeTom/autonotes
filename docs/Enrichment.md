# Enrichment: vendor tables

Drop vendor parametric-selector exports into `Import files/`, or run `dsvault enrich FILE…`. A recognised table is stored in the first `[enrichment] folders` entry (`Parametrics/` by default) and applied at once to the documents whose part numbers it lists. A refreshed export with the same file name replaces the stored one; the old one moves to `Parametrics/0archive/`, named with its export date. A byte-identical copy is renamed `DUPLICATE - <name>`, and a table no adapter recognises is left as `REVIEW - <name>`. Tables placed in the folder by hand are read too.

Today there is one adapter, **TI's parametric selector** (`.xlsx` as downloaded; TI's stylesheet defeats openpyxl, so the sheet XML is read directly — `xlsx_to_csv.py`). Columns are matched by header name, never by position; every column is kept, mapped or not.

A matching document (by part number) gets the whole export row under `enrichment.ti_export` and `ti_export` readings on its parameters, which then corroborate or contest the document. The export is right more often than extraction (99 % fill on Vin/Vout), but not always — three kinds of disagreement were found, and which side to trust differs:

| Kind | Example | Trust |
|---|---|---|
| vendor database error | TPS55287 export says Vin max 30; its own description and datasheet say 36 | the datasheet |
| selector-only derated figure | TPS55288 Vout max 21.26; the datasheet says 22 | both, different meanings |
| bad extraction | TPS54202 read as Vout 0.1–7 V; TI says 0.6–26 | the export |

`ti_overrides.json` holds vetted corrections (part → field → value, with `why` and `checked`), applied after the export so a refreshed export cannot reinstate a known-bad value. `dsvault verify` checks that every enriched value still matches the export file it cites.

## Adapters

`dsvault enrich --list` shows the adapters installed. A package adds one under the `datasheet_vault.enrichment` entry-point group:

```toml
[project.entry-points."datasheet_vault.enrichment"]
acme = "acme_tables:AcmeSelector"
```

An adapter is a class with:

| Member | |
|---|---|
| `name` | source id on every reading and under `enrichment.<name>` in `.data.json` |
| `flag_prefix` | its mismatch flag is `<prefix>_datasheet_mismatch` |
| `detect(path) -> bool` | recognise the file from its headers; never raise |
| `load(path) -> Export` | `Export(adapter, file, category, date, rows)`, `rows` keyed by `enrichment.norm(part number)` |
| `values(rec) -> dict` | the row as fields. `vin_min`, `vin_max`, `vout_min`, `vout_max`, `iout_max` become readings; the rest is kept in the data file |
| `part_of(rec) -> str` | the part number as the table wrote it |
| `unmapped(rec) -> dict` | columns not mapped to a field (kept) |
| `richness(rec) -> int` | how much a row carries, to choose between rows for one part |

Built-in adapters come first. Where two tables give a reading for the same parameter, the first adapter's reading takes part in reconciliation; every reading is kept.
