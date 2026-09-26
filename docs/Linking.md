# Linking documents to parts

`dsvault link` (part of `dsvault rebuild` and every ingest pass) links application notes, manuals, errata and papers to the datasheets in the library.

**Targets:** every datasheet's part numbers: `document.parts`, the card's `part`, and the part at the start of its file name. A part number has at least 4 characters, including a letter and a digit.

**Links**, each with its evidence:

| In `.data.json` | On the card | When |
|---|---|---|
| `document.relates_to` | `related` | the part is in the document's file name or title, or the text names it on 3 or more pages |
| `document.relates_to_suggested` | `related_suggested` | the text names it on 1 or 2 pages |

A person decides with two card properties, lists of card links or part numbers:

```yaml
related_confirmed: ["[[SX1262_DS]]", LR1121]   # always linked
related_rejected: [SX1276]                     # never linked
```

**The other direction:** each datasheet card embeds a query listing the documents whose cards link to it (papers included, through their `.card.md`), so it can't go out of date. The `Related documents` view lists every document with links.

The database has one row per link in `relations(doc, related_doc, part, status, evidence)`, where `status` is `confirmed` or `suggested`.
