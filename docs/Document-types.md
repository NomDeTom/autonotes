# Document types

Every document has a `doc_type`. It decides which parts of `.data.json` are filled:

| Type | Text | Spec rows | Key parameters | Registers | Extra |
|---|---|---|---|---|---|
| `datasheet` | ✓ | ✓ | ✓ | ✓ | |
| `user_manual` | ✓ | ✓ | | ✓ | |
| `reference_manual` | ✓ | ✓ | | ✓ | |
| `app_note` | ✓ | ✓ | | | |
| `errata` | ✓ | | | | |
| `paper` | ✓ | | | | `document.paper`: title, authors, year, venue, DOI / arXiv, abstract, outline |

Every type gets the full-text sidecar and a card, `<name>.md` beside the PDF. For a paper that is `Papers/attachments/<slug>.md`. Every type except `datasheet` is linked to the parts it concerns (see [Linking](Linking.md)).

## Detection

First hit wins; the evidence is kept in `document.doc_type_evidence`.

1. `doc_type_override: <type>` on the card, set by a person;
2. under `Papers/`: a paper;
3. the file name: `_UM_`, "user manual/guide" → `user_manual`; "errata" → `errata`; `TRM`, "reference manual" → `reference_manual`; `AN…`, `DN…`, `SLVA…`, `SWRA…`, `TB…`, "application note" → `app_note`;
4. the title page: page 1, read together with the pages after it up to the first with real text (200 characters, at most page 3), so a blank leaf or publisher's cover sheet is read past:
   - `paper`: a DOI or arXiv id, or "Abstract" together with an author affiliation (an email address, university, institute, department) or a keyword line ("Index Terms", "Keywords:") in the first 40 lines;
   - in the first 12 lines, at the start of a line: "Errata (sheet)", "Application note", "User's manual/guide", "(Technical) reference manual";
5. otherwise `datasheet`.

The filing plan shows the detected type in `doc_type` and `detected`. Change `doc_type` in the plan before `autonotes file apply` and the new card gets `doc_type_override`. Later, edit `doc_type_override` on the card and run `autonotes rebuild --only <name>`.

## Papers

A paper goes to `Papers/attachments/<slug>.pdf`, not `Library/`. The slug, `<first-author>-<year>-<three title words>`, is proposed from the title page. To read the title and authors reliably, filing converts the paper with Docling first (a few pages; the conversion is cached and reused by the extraction step). The plan row is left undecided (`?`) for a person to name when:

- Docling is not available: the slug is still proposed, from plain text, for a person to check;
- no author or year is found, for example in an anonymised submission;
- the slug is taken. Like every card, a paper's has a generated part (title, authors, year, venue, DOI / arXiv id, related parts) and `## Notes`, which is the reading and belongs to a person. Filing starts the Notes as a skeleton: `Read on`, `Relevance`, the abstract as published, empty `What it claims` and `Numbers and models worth lifting` sections, and the outline. The `Papers` view (`Views/Papers.base`) lists the papers.

**Older vaults** kept the reading as a separate note, `Papers/<slug>.md`, which has the same name as the card. `autonotes papers merge-notes` lists them; `--apply` moves each note's text under the card's `## Notes`, with its headings one level down and its title line dropped, since the card has the title. It keeps a backup and a journal in `~/.local/state/autonotes/`, and `--undo JOURNAL` restores the notes. Every `[[<slug>]]` link keeps working. Until a vault is merged, `autonotes cards` skips those papers and `autonotes verify` reports them.
