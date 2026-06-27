# Migrating Legacy Yo Data

Version 1 uses a new schema and command surface. The importer reads an old Milvus Lite database from
a temporary copy, preserves namespace names as libraries, and re-embeds text with the configured v1
embedding model.

```bash
yo-local-agent migrate --data-dir /path/to/old/yo/data --json
```

The source directory must contain `milvus_lite.db` or `milvus.db`. The importer:

1. Copies the database into a temporary directory.
2. Reads collections named `yo_*`.
3. Groups legacy chunks by source.
4. Skips content already present in the destination library.
5. Re-embeds and writes v1 chunks.
6. Emits document, chunk, and duplicate counts.

It never modifies or deletes the source database. Legacy embeddings are not reused because the old
schema did not record their model provenance.
