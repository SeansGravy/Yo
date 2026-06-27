"""Document loading, chunking, hashing, and ingestion."""

from __future__ import annotations

import csv
import hashlib
import json
import mimetypes
import uuid
from dataclasses import dataclass
from pathlib import Path

from .models import Chunk, DocumentRecord
from .ollama_client import ModelClient
from .state import StateStore
from .vector_store import VectorStore, validate_library

TEXT_SUFFIXES = {
    ".txt",
    ".md",
    ".rst",
    ".py",
    ".js",
    ".ts",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | {".pdf", ".docx", ".xlsx"}


@dataclass(frozen=True)
class Section:
    text: str
    page: int | None = None


class IngestionService:
    def __init__(self, state: StateStore, vectors: VectorStore, model: ModelClient) -> None:
        self.state = state
        self.vectors = vectors
        self.model = model

    def ingest_path(self, path: Path, library: str) -> list[DocumentRecord]:
        library = validate_library(library)
        if not path.exists():
            raise FileNotFoundError(path)
        files = (
            [path] if path.is_file() else sorted(item for item in path.rglob("*") if item.is_file())
        )
        supported = [item for item in files if item.suffix.lower() in SUPPORTED_SUFFIXES]
        if not supported:
            raise ValueError("path contains no supported documents")
        records = []
        for item in supported:
            record = self.ingest_file(item, library)
            if record:
                records.append(record)
        return records

    def ingest_file(
        self, path: Path, library: str, *, source_label: str | None = None
    ) -> DocumentRecord | None:
        library = validate_library(library)
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if self.state.has_document(library, digest):
            return None

        document_id = str(uuid.uuid4())
        sections = load_sections(path)
        source = source_label or str(path)
        chunks = make_chunks(sections, document_id, library, source)
        if not chunks:
            raise ValueError(f"document has no extractable text: {path}")
        embeddings = self.model.embed([chunk.text for chunk in chunks])
        media_type = mimetypes.guess_type(path.name)[0]
        if path.suffix.lower() in {".md", ".rst"}:
            media_type = "text/markdown" if path.suffix.lower() == ".md" else "text/plain"
        record = DocumentRecord(
            id=document_id,
            library=library,
            source=source,
            sha256=digest,
            media_type=media_type or "application/octet-stream",
            chunk_count=len(chunks),
        )
        self.state.create_library(library)
        self.vectors.add(chunks, embeddings)
        try:
            self.state.add_document(record)
        except Exception:
            self.vectors.delete_document(document_id)
            raise
        return record


def load_sections(path: Path) -> list[Section]:
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        if suffix == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as handle:
                rows = [" | ".join(row) for row in csv.reader(handle)]
            return [Section("\n".join(rows))]
        if suffix == ".json":
            parsed = json.loads(path.read_text(encoding="utf-8"))
            return [Section(json.dumps(parsed, indent=2, ensure_ascii=False))]
        return [Section(path.read_text(encoding="utf-8"))]
    if suffix == ".pdf":
        from pypdf import PdfReader

        return [
            Section(page.extract_text() or "", index + 1)
            for index, page in enumerate(PdfReader(path).pages)
        ]
    if suffix == ".docx":
        from docx import Document

        document = Document(str(path))
        return [Section("\n".join(paragraph.text for paragraph in document.paragraphs))]
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        sections = []
        for sheet in workbook.worksheets:
            lines = [
                " | ".join("" if value is None else str(value) for value in row)
                for row in sheet.iter_rows(values_only=True)
            ]
            sections.append(Section(f"Sheet: {sheet.title}\n" + "\n".join(lines)))
        workbook.close()
        return sections
    raise ValueError(f"unsupported document type: {suffix}")


def make_chunks(
    sections: list[Section],
    document_id: str,
    library: str,
    source: str,
    *,
    size: int = 1200,
    overlap: int = 180,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    ordinal = 0
    for section in sections:
        text = "\n".join(line.rstrip() for line in section.text.splitlines()).strip()
        start = 0
        while start < len(text):
            end = min(len(text), start + size)
            if end < len(text):
                boundary = text.rfind("\n", start + size // 2, end)
                if boundary > start:
                    end = boundary
            value = text[start:end].strip()
            if value:
                chunks.append(
                    Chunk(
                        id=str(uuid.uuid4()),
                        document_id=document_id,
                        library=library,
                        source=source,
                        text=value,
                        ordinal=ordinal,
                        page=section.page,
                    )
                )
                ordinal += 1
            if end >= len(text):
                break
            start = max(start + 1, end - overlap)
    return chunks
