# Running it

## The ingest: one command for everything

```bash
autonotes ingest              # process the inbox
autonotes ingest --dry-run    # say what would happen
autonotes ingest --refresh    # absorb newer Docling/OCR output into existing documents
autonotes ingest --nightly    # the deferred long documents, then a full check
autonotes rebuild             # sidecars, cards, database and checks for the whole vault
```

Every command takes `--vault PATH`; without it the vault comes from [Configuration](Configuration.md).

One pass:

1. **settle** — waits until each file has stopped growing (sync tools write in pieces) and ignores their temporary files;
   - vendor tables (`.xlsx`, `.csv`) go first, to [Enrichment](Enrichment.md), so documents filed in the same pass get them;
2. **file** — `autonotes file plan` → `apply`, journalled:
   - byte-identical to a filed PDF → renamed `DUPLICATE - <name>`, left in the inbox;
   - same document, not newer, different bytes → renamed `REVIEW - <name>` for a person (remove the prefix to retry);
   - renamed by you from `REVIEW - <name>` to `SUPERSEDED - <name>` → `Library/SUPERSEDED - <name>/`, its card pointing at the current version, which has to be filed already. Old versions are kept but not read, so their values stay out of the database;
   - a paper → `Papers/attachments/<slug>.pdf`, with a reading note ([Document types](Document-types.md));
   - otherwise → `Library/<clean name>/`, with a starter card;
3. **extract** — Docling for documents up to `[ingest] max_pages` (default 250; longer ones get pypdf text now and Docling in the nightly run), OCR for documents without a text layer, pdfplumber / pdftotext only if Docling is unavailable or disabled (`autonotes doctor` shows which);
4. **build** — sidecars for the new documents, links, cards for them and for documents whose links changed, then the database and the checks;
5. **refresh** — documents whose Docling cache has grown since their sidecars were built;
6. **report** — a dated block in `Import log.md`.

Only one pass runs at a time; a pass repeats while files keep arriving. Plans, journals and run logs live in `$XDG_STATE_HOME/autonotes-ingest/`, not in the vault.

## Automatically, when a file lands

`systemd/` holds user units (Linux, or WSL with `[boot] systemd=true`):

| Unit | Does |
|---|---|
| `autonotes-ingest.path` | runs a pass when anything changes in the inbox (inotify) |
| `autonotes-ingest.timer` | 2 min after boot, then every 30 min — missed events, files present at boot |
| `autonotes-nightly.timer` | 03:00, `Persistent=true` — deferred long documents, full check |

```bash
cp systemd/ingest.env.example ~/.config/autonotes/ingest.env    # edit AUTONOTES_VAULT, DOCLING_PYTHON
systemd/install.sh                    # install, enable, start (re-run after editing or upgrading)
systemd/install.sh --remove
loginctl enable-linger $USER          # run without a login session
```

Watch a Linux filesystem, not a Windows drive mounted into WSL (`/mnt/…`): inotify does not work over 9p.

`install.sh` uses the `autonotes` on `PATH`, else the checkout's `.venv/bin/autonotes`, else `AUTONOTES=/path/to/autonotes`.

## Step by step

Every stage is also a command, safe to re-run (`autonotes <command> --help` for its options):

| Command | Does |
|---|---|
| `autonotes file plan <files/dirs> -o plan.tsv` | propose filing: identity by sha256, clean names, newer versions, category; writes an editable plan, touches nothing |
| `autonotes file apply plan.tsv [--skip-undecided]` | execute a reviewed plan; refuses if anything changed since; journals every move |
| `autonotes file undo journal.json` / `check` | reverse a filing / audit the vault's names and links |
| `autonotes file rename` | apply pending `fix: name = …` / `superseded_by = …` renames now |
| `autonotes extract PDF… [--ocr] [--pages A-B]` | Docling conversion in 10-page chunks, resumable, cached by content hash in `<cache>/docling/<sha>` (`--ocr`: separate cache) |
| `autonotes sidecars [--pdf PDF]…` | write `.text.txt` + `.data.json` |
| `autonotes link` | link app notes, manuals, errata and papers to the parts they concern ([Linking](Linking.md)) |
| `autonotes cards [--doc NAME]…` | write the Obsidian cards |
| `autonotes db` | rebuild `autonotes.sqlite` |
| `autonotes verify [--min-registers N]` | the gate: exits non-zero on any failure |
| `autonotes papers inventory / extract / outline / skeleton / render` | research papers: metadata, text, outline, a skeleton reading note, page images |
| `autonotes papers merge-notes [--apply / --undo J]` | move older separate reading notes under the paper's card ([Document types](Document-types.md)) |
| `autonotes trm index / toc / find / regs / pins` | page-indexed search in long reference manuals |
| `autonotes migrate plan / apply / undo` | move a folder-per-category vault to the Library layout |
| `autonotes enrich FILE… / --list` | store vendor tables and apply them / list the adapters ([Enrichment](Enrichment.md)) |
| `autonotes doctor` | readers installed and missing, settings in use |
| `autonotes config show / migrate` | effective vault settings; write `autonotes.toml` from older settings |
| `python eval/compare_readers.py` | measure Docling against pdfplumber / pdftotext on your library (from a checkout) |
