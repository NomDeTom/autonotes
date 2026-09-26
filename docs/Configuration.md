# Configuration

Two files. The vault's settings sync with the vault; paths on one machine do not.

## Machine: `~/.config/datasheet-vault/config.toml`

(`$XDG_CONFIG_HOME/datasheet-vault/config.toml`)

```toml
vault = "/home/me/Notes/AutoNotes"          # the default for --vault
cache_dir = "/home/me/.cache/datasheet-vault" # Docling and parser caches; GBs on a big library
docling_python = "/home/me/docling-venv/bin/python"  # only if Docling lives in another venv
```

| Key | Environment variable (wins) | Default |
|---|---|---|
| `vault` | `DSVAULT_VAULT`, then `AUTONOTES_VAULT` | see "Finding the vault" |
| `cache_dir` | `DSVAULT_CACHE_DIR` | `output/` in a source checkout if it exists, else `$XDG_CACHE_HOME/datasheet-vault` |
| `docling_python` | `DOCLING_PYTHON` | Docling in the same environment |

`dsvault init PATH --set-default` writes `vault`.

The cache is addressed by the PDF's sha256. Moving or renaming a PDF keeps its conversion, and two vaults on one machine can share a cache.

## Vault: `<vault>/datasheet-vault.toml`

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

Every key is optional; a missing key takes the default shown. `dsvault config show` prints the effective settings.

- **`[readers] enabled`**: a reader not listed is not used, even if installed. Removing `docling` makes the pipeline ignore existing Docling caches too, and read with pdfplumber and pypdf. `dsvault doctor` lists each reader, whether it is installed, and what it produces.
- **Older settings.** A vault without `datasheet-vault.toml` keeps what it had before: filing rules from `.filing-rules.json`, and `INGEST_MAX_PAGES`, `INGEST_SETTLE_SECONDS`, `INGEST_OCR` from the environment. `dsvault config migrate` writes the file from those. After that the old ones are no longer read.

## Finding the vault

First hit wins:

1. `--vault PATH`;
2. `DSVAULT_VAULT` or `AUTONOTES_VAULT`, else `vault` in the machine config;
3. a `.autonotes-vault` file at the root of a source checkout (older setups);
4. `~/AutoNotes`, `~/Documents/AutoNotes`, or one folder below either.

`PATH` may be the folder holding `Library/` or its parent.
