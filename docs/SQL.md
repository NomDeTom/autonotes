# SQL

```sql
-- converters that take ≥ 24 V in, where the value is corroborated
SELECT doc, min, max FROM params WHERE key = 'vin' AND max >= 24 AND confidence = 'high';
-- boost converters that start from 1 V or less (`vin` min is only what they keep running at)
SELECT doc, typ, max FROM params WHERE key = 'vstart' AND max <= 1;
-- cards you tagged, with a value defined in autonotes.toml
SELECT p.doc, p.typ, p.unit FROM params p JOIN card_properties c USING (doc)
  WHERE p.key = 'iq' AND c.property = 'tags' AND c.value = 'solar';
-- what needs a person
SELECT doc, key FROM params WHERE contested AND verified_by IS NULL;
-- why a value is contested
SELECT source, extractor, page, file, min, max FROM readings WHERE doc = 'tps55287' AND key = 'vin';
-- full-text search with page numbers
SELECT doc, page, snippet(pages, 2, '[', ']', '…', 12) FROM pages WHERE pages MATCH 'IQ NEAR polarity';
```

Tables: `documents`, `params`, `readings`, `spec_rows`, `registers`, `register_fields`, `enrichment`, `card_properties` (what you added to the cards), and `pages` (FTS5). Rebuilt from the sidecars in seconds, written atomically; never edit it.
