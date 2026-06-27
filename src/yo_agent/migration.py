"""Read-only importer for legacy Yo Milvus Lite namespaces."""

from __future__ import annotations

import hashlib
import shutil
import tempfile
import uuid
from collections import defaultdict
from pathlib import Path

from .application import Application
from .models import Chunk, DocumentRecord
from .vector_store import validate_library


def migrate_legacy(data_dir: Path, application: Application) -> dict[str, object]:
    candidates = [data_dir / "milvus_lite.db", data_dir / "milvus.db"]
    source_db = next((path for path in candidates if path.exists()), None)
    if source_db is None:
        raise FileNotFoundError("no legacy milvus_lite.db or milvus.db found")

    libraries_report: dict[str, int] = {}
    documents_imported = 0
    chunks_imported = 0
    duplicates_skipped = 0
    with tempfile.TemporaryDirectory(prefix="yo-legacy-") as directory:
        copy = Path(directory) / "legacy.db"
        shutil.copy2(source_db, copy)
        from pymilvus import MilvusClient

        client = MilvusClient(str(copy))
        for collection in client.list_collections():
            if not collection.startswith("yo_"):
                continue
            library = validate_library(collection.removeprefix("yo_").lower().replace(".", "-"))
            rows = client.query(
                collection,
                filter="id >= 0",
                output_fields=["id", "text", "source"],
                limit=16384,
            )
            grouped: dict[str, list[str]] = defaultdict(list)
            for row in rows:
                text = str(row.get("text", "")).strip()
                if text:
                    grouped[str(row.get("source") or f"legacy:{collection}")].append(text)

            imported_for_library = 0
            for source, texts in grouped.items():
                digest = hashlib.sha256("\n\n".join(texts).encode()).hexdigest()
                if application.state.has_document(library, digest):
                    duplicates_skipped += 1
                    continue
                document_id = str(uuid.uuid4())
                chunks = [
                    Chunk(
                        id=str(uuid.uuid4()),
                        document_id=document_id,
                        library=library,
                        source=source,
                        text=text,
                        ordinal=index,
                    )
                    for index, text in enumerate(texts)
                ]
                embeddings = application.model.embed(texts)
                application.vectors.add(chunks, embeddings)
                record = DocumentRecord(
                    id=document_id,
                    library=library,
                    source=source,
                    sha256=digest,
                    media_type="application/x-yo-legacy",
                    chunk_count=len(chunks),
                )
                try:
                    application.state.add_document(record)
                except Exception:
                    application.vectors.delete_document(document_id)
                    raise
                imported_for_library += len(chunks)
                documents_imported += 1
                chunks_imported += len(chunks)
            libraries_report[library] = imported_for_library
        client.close()
    return {
        "source": str(source_db),
        "libraries": libraries_report,
        "documents_imported": documents_imported,
        "chunks_imported": chunks_imported,
        "duplicates_skipped": duplicates_skipped,
    }
