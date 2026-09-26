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

Every type gets the full-text sidecar and a card. A paper's card is `Papers/attachments/<slug>.card.md`: `Papers/<slug>.md` is the reading note, and file names are unique in a vault. Every type except `datasheet` is linked to the parts it concerns (see [Linking](Linking.md)).

## Detection

First hit wins; the evidence is kept in `document.doc_type_evidence`.

1. `doc_type_override: <type>` on the card, set by a person;
2. under `Papers/`: a paper;
3. the file name: `_UM_`, "user manual/guide" → `user_manual`; "errata" → `errata`; `TRM`, "reference manual" → `reference_manual`; `AN…`, `DN…`, `SLVA…`, `SWRA…`, `TB…`, "application note" → `app_note`;
4. the title page: page 1, read together with the pages after it up to the first with real text (200 characters, at most page 3), so a blank leaf or publisher's cover sheet is read past:
   - `paper`: a DOI or arXiv id, or "Abstract" together with an author affiliation (an email address, university, institute, department) or a keyword line ("Index Terms", "Keywords:") in the first 40 lines;
   - in the first 12 lines, at the start of a line: "Errata (sheet)", "Application note", "User's manual/guide", "(Technical) reference manual";
5. otherwise `datasheet`.

The filing plan shows the detected type in `doc_type` and `detected`. Change `doc_type` in the plan before `dsvault file apply` and the new card gets `doc_type_override`. Later, edit `doc_type_override` on the card and run `dsvault rebuild --only <name>`.

## Papers

A paper goes to `Papers/attachments/<slug>.pdf`, not `Library/`. The slug, `<first-author>-<year>-<three title words>`, is proposed from the title page. To read the title and authors reliably, filing converts the paper with Docling first (a few pages; the conversion is cached and reused by the extraction step). The plan row is left undecided (`?`) for a person to name when:

- Docling is not available: the slug is still proposed, from plain text, for a person to check;
- no author or year is found, for example in an anonymised submission;
- the slug is taken. Filing writes `Papers/<slug>.md`, a reading note with the title, authors, venue, identifier, original file name, abstract and outline filled in. The reading itself is left to a person. The card, rewritten on every run, carries the title, authors, year, venue, DOI / arXiv id, a link to the note and the paper's `related` parts; the note is never written to after filing. The `Papers` view (`Views/Papers.base`) lists the cards.
