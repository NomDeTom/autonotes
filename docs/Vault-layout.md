# The vault

The pipeline works on one folder inside an Obsidian vault (called `AutoNotes/` here):

```
AutoNotes/
├── Import files/               the inbox
├── Library/<doc>/              one folder per document (identity = the PDF's sha256)
│   ├── <doc>.pdf
│   ├── <doc>.md                the card
│   ├── <doc>.text.md           full text
│   └── <doc>.data.json         typed data
├── Papers/                     research papers (<first-author>-<year>-<topic>), same sidecars
├── Topics/                     your summary / comparison pages, with embedded queries
├── Parametrics/                vendor parametric exports used for enrichment (.xlsx / .csv)
├── Views/                      Obsidian Bases views (templates ship with the package)
├── datasheet-vault.toml        settings that travel with the vault (see Configuration)
├── Import log.md               what each ingest pass did
└── autonotes.sqlite            derived; gitignore it
```

How the vault is found, and what goes in `datasheet-vault.toml`: [Configuration](Configuration.md). The older folder-per-category layout (`AutoNotes/Reference Material/`) is still recognised, for migration.

**A new vault:** `dsvault init PATH`.

**An existing folder-per-category vault** (`Reference Material/<Category>/attachments/`): see [Migration](Migration.md).
