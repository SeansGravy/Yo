"""Milvus Lite chunk storage behind a narrow, testable interface."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from .models import Chunk, SearchHit

COLLECTION_NAME = "yo_chunks_v1"
_LIBRARY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


def validate_library(name: str) -> str:
    normalized = name.strip().lower()
    if not _LIBRARY.fullmatch(normalized):
        raise ValueError("library names must match [a-z0-9][a-z0-9_-]{0,62}")
    return normalized


class VectorStore(Protocol):
    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None: ...

    def search(
        self, library: str, vector: list[float], limit: int, query: str = ""
    ) -> list[SearchHit]: ...

    def delete_library(self, library: str) -> None: ...

    def delete_document(self, document_id: str) -> None: ...


class MilvusVectorStore:
    def __init__(self, path: Path, dimension: int) -> None:
        from pymilvus import DataType, MilvusClient

        path.parent.mkdir(parents=True, exist_ok=True)
        self.client = MilvusClient(str(path))
        if not self.client.has_collection(COLLECTION_NAME):
            schema = self.client.create_schema(auto_id=False, enable_dynamic_field=False)
            schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=64)
            schema.add_field("document_id", DataType.VARCHAR, max_length=64)
            schema.add_field("library", DataType.VARCHAR, max_length=64)
            schema.add_field("source", DataType.VARCHAR, max_length=2048)
            schema.add_field("text", DataType.VARCHAR, max_length=65535)
            schema.add_field("ordinal", DataType.INT64)
            schema.add_field("page", DataType.INT64)
            schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=dimension)
            index = self.client.prepare_index_params()
            index.add_index("embedding", index_type="AUTOINDEX", metric_type="COSINE")
            self.client.create_collection(COLLECTION_NAME, schema=schema, index_params=index)
        self.client.load_collection(COLLECTION_NAME)

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunk and embedding counts differ")
        records = []
        for chunk, embedding in zip(chunks, embeddings, strict=True):
            record = chunk.model_dump()
            record["page"] = chunk.page if chunk.page is not None else -1
            record["embedding"] = embedding
            records.append(record)
        if records:
            self.client.insert(COLLECTION_NAME, records)

    def search(
        self, library: str, vector: list[float], limit: int, query: str = ""
    ) -> list[SearchHit]:
        library = validate_library(library)
        rows = self.client.search(
            COLLECTION_NAME,
            data=[vector],
            filter=f'library == "{library}"',
            limit=max(limit * 3, 20),
            output_fields=["document_id", "library", "source", "text", "ordinal", "page"],
        )
        hits: list[SearchHit] = []
        for row in rows[0] if rows else []:
            entity = row.get("entity", {})
            page = int(entity.get("page", -1))
            vector_score = float(row.get("distance", 0.0))
            score = min(1.0, vector_score + 0.5 * lexical_score(query, str(entity["text"])))
            hits.append(
                SearchHit(
                    id=str(row["id"]),
                    document_id=str(entity["document_id"]),
                    library=str(entity["library"]),
                    source=str(entity["source"]),
                    text=str(entity["text"]),
                    ordinal=int(entity["ordinal"]),
                    page=page if page >= 0 else None,
                    score=score,
                )
            )
        return sorted(hits, key=lambda hit: hit.score, reverse=True)[:limit]

    def delete_library(self, library: str) -> None:
        library = validate_library(library)
        self.client.delete(COLLECTION_NAME, filter=f'library == "{library}"')

    def delete_document(self, document_id: str) -> None:
        if not re.fullmatch(r"[0-9a-f-]{36}", document_id):
            raise ValueError("invalid document id")
        self.client.delete(COLLECTION_NAME, filter=f'document_id == "{document_id}"')


class MemoryVectorStore:
    """Deterministic in-memory store for tests and evaluation."""

    def __init__(self) -> None:
        self.rows: list[tuple[Chunk, list[float]]] = []

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        self.rows.extend(zip(chunks, embeddings, strict=True))

    def search(
        self, library: str, vector: list[float], limit: int, query: str = ""
    ) -> list[SearchHit]:
        def cosine(candidate: list[float]) -> float:
            dot = sum(a * b for a, b in zip(candidate, vector, strict=True))
            left = sum(a * a for a in candidate) ** 0.5
            right = sum(a * a for a in vector) ** 0.5
            return dot / (left * right) if left and right else 0.0

        ranked = sorted(
            (
                (chunk, min(1.0, cosine(embedding) + 0.5 * lexical_score(query, chunk.text)))
                for chunk, embedding in self.rows
                if chunk.library == library
            ),
            key=lambda item: item[1],
            reverse=True,
        )[:limit]
        return [SearchHit(**chunk.model_dump(), score=score) for chunk, score in ranked]

    def delete_library(self, library: str) -> None:
        self.rows = [row for row in self.rows if row[0].library != library]

    def delete_document(self, document_id: str) -> None:
        self.rows = [row for row in self.rows if row[0].document_id != document_id]


_STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "does",
    "for",
    "how",
    "is",
    "of",
    "the",
    "to",
    "what",
    "when",
    "who",
}


def lexical_score(query: str, text: str) -> float:
    if not query:
        return 0.0
    query_tokens = {
        token for token in re.findall(r"[a-z0-9]+", query.lower()) if token not in _STOP_WORDS
    }
    if not query_tokens:
        return 0.0
    text_tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    return len(query_tokens & text_tokens) / len(query_tokens)
