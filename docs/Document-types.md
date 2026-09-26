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

All types get the full-text sidecar, and all except papers get a card. Every type except `datasheet` is linked to the parts it concerns (see [Linking](Linking.md)).

## Detection

First hit wins; the evidence is kept in `document.doc_type_evidence`.

1. `doc_type_override: <type>` on the card, set by a person;
2. under `Papers/`: a paper;
3. the file name: `_UM_`, "user manual/guide" → `user_manual`; "errata" → `errata`; `TRM`, "reference manual" → `reference_manual`; `AN…`, `DN…`, `SLVA…`, `SWRA…`, `TB…`, "application note" → `app_note`;
4. the title block of page 1 (its first 12 lines): a DOI or arXiv id → `paper`; "Errata (sheet)", "Application note", "User's manual/guide", "(Technical) reference manual" at the start of a line;
5. otherwise `datasheet`.

The filing plan shows the detected type in `doc_type` and `detected`. Change `doc_type` in the plan before `dsvault file apply` and the new card gets `doc_type_override`. Later, edit `doc_type_override` on the card and run `dsvault rebuild --only <name>`.

## Papers

A paper goes to `Papers/attachments/<slug>.pdf`, not `Library/`. The slug, `<first-author>-<year>-<three title words>`, is proposed from page 1. If no author or year is found (an anonymised submission), or the slug is taken, the plan row is left undecided (`?`) for a person to name. Filing writes `Papers/<slug>.md`, a reading note with the title, authors, venue, identifier, original file name, abstract and outline filled in. The reading itself is left to a person. The `Papers` view (`Views/Papers.base`) lists the notes.
