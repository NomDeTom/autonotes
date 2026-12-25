# Configuration

Two files. The vault's settings sync with the vault; paths on one machine do not.

## Machine: `~/.config/autonotes/config.toml`

(`$XDG_CONFIG_HOME/autonotes/config.toml`)

```toml
vault = "/home/me/Notes/AutoNotes"          # the default for --vault
cache_dir = "/home/me/.cache/autonotes" # Docling and parser caches; GBs on a big library
docling_python = "/home/me/docling-venv/bin/python"  # only if Docling lives in another venv
```

| Key | Environment variable (wins) | Default |
|---|---|---|
| `vault` | `AUTONOTES_VAULT` | see "Finding the vault" |
| `cache_dir` | `AUTONOTES_CACHE_DIR` | `output/` in a source checkout if it exists, else `$XDG_CACHE_HOME/autonotes` |
| `docling_python` | `DOCLING_PYTHON` | Docling in the same environment |

`autonotes init PATH --set-default` writes `vault`.

The cache is addressed by the PDF's sha256. Moving or renaming a PDF keeps its conversion, and two vaults on one machine can share a cache.

## Vault: `<vault>/autonotes.toml`

```toml
[ingest]
max_pages = 250        # longer documents get pypdf text at import, Docling in the nightly run
settle_seconds = 20    # a file must stop changing this long before it is filed
ocr = true             # OCR PDFs without a text layer (needs the [ocr] extra)

[readers]
enabled = ["docling", "rapidocr", "pdfplumber", "pypdf", "pdftotext"]

[enrichment]
folders = ["Parametrics"]       # folders, relative to the vault, holding vendor tables

[[filing.rules]]                # first hit wins
match = "(?i)^(SX1[2-3]\\d|LR1[12]\\d)"   # tests the file name
folder = "RF/LoRa"              # becomes the card's category

[[filing.rules]]
text = "(?i)USB\\s+hub"         # tests page 1
folder = "Comms"
```

### Key values of your own

`params` holds vin, vout, iout, fsw and vstart for each datasheet. A `[[params]]` table adds another, without code:

```toml
[[params]]
key = "iq"                              # name in the database and on the cards
unit = "µA"                             # readings are converted to it
rows = ["quiescent current"]            # spec-table rows whose parameter contains this
not = ["shutdown", "disabled"]          # skip a row whose parameter or conditions contain this
text = ["{value} quiescent current"]    # optional: feature-list wordings, pages 1-3
topology = ["boost", "buck-boost"]      # optional: only these; `product_type` works the same way
pick = "max"                            # several rows: the highest (default) or the lowest ("min")
```

`autonotes values --dry-run` lists what the definitions find; `autonotes values` applies them, in seconds, from the sidecars. `ingest` applies them to the whole library by itself when they change, and to each new document. Case, spaces and hyphens do not matter in `rows` and `not`.

A value is `high` confidence when the table and the text agree, `medium` from one of them, and `low` (flagged `<key>_several_rows`) when several rows with different figures matched: narrow it with `not`. All the matching rows are kept in `readings`. The card shows `iq_min`, `iq_typ` and `iq_max`, whichever the datasheet gives; removing the definition removes them. The test conditions of the row used, and the footnote it points to, are stored with the value (`conditions` and `note` in `params`; under the table on the card).

To set figures by hand, use the card's `fix` list, in the configured unit. Each entry replaces that figure only; `iq = 5` alone means the maximum. `vstart` takes the same endings.

```yaml
fix:
  - iq_typ = 5
  - iq_max = 7.5
  - iq_note = VOUT side
```

Every key is optional; a missing key takes the default shown. `autonotes config show` prints the effective settings.

- **`[readers] enabled`**: a reader not listed is not used, even if installed. Removing `docling` makes the pipeline ignore existing Docling caches too, and read with pdfplumber and pypdf. `autonotes doctor` lists each reader, whether it is installed, and what it produces.
- **Older settings.** A vault without `autonotes.toml` keeps what it had before: filing rules from `.filing-rules.json`, and `INGEST_MAX_PAGES`, `INGEST_SETTLE_SECONDS`, `INGEST_OCR` from the environment. `autonotes config migrate` writes the file from those. After that the old ones are no longer read.

## Finding the vault

First hit wins:

1. `--vault PATH`;
2. `AUTONOTES_VAULT`, else `vault` in the machine config;
3. a `.autonotes-vault` file at the root of a source checkout (older setups);
4. `~/AutoNotes`, `~/Documents/AutoNotes`, or one folder below either.

`PATH` may be the folder holding `Library/` or its parent.
