from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook
from pypdf import PdfWriter

from yo_agent.ingestion import Section, load_sections, make_chunks
from yo_agent.models import Chunk
from yo_agent.vector_store import MemoryVectorStore, lexical_score, validate_library


@pytest.mark.parametrize("valid", ["default", "my_docs", "team-1"])
def test_validate_library(valid: str) -> None:
    assert validate_library(valid) == valid


@pytest.mark.parametrize("invalid", ["", "Has Space", "../escape", "a" * 64])
def test_validate_library_rejects_invalid(invalid: str) -> None:
    with pytest.raises(ValueError):
        validate_library(invalid)


def test_lexical_score_ignores_stop_words() -> None:
    assert lexical_score("What does Delta Policy block?", "Delta Policy blocks IAM") == 2 / 3
    assert lexical_score("the and is", "anything") == 0


def test_make_chunks_preserves_page_and_overlap() -> None:
    chunks = make_chunks(
        [Section("alpha " * 500, page=3)], "doc", "library", "source", size=200, overlap=20
    )
    assert len(chunks) > 2
    assert all(chunk.page == 3 for chunk in chunks)
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))


def test_text_json_csv_loaders(tmp_path: Path) -> None:
    text = tmp_path / "a.md"
    text.write_text("hello")
    assert load_sections(text)[0].text == "hello"
    data = tmp_path / "a.json"
    data.write_text(json.dumps({"alpha": 1}))
    assert '"alpha": 1' in load_sections(data)[0].text
    csv_file = tmp_path / "a.csv"
    csv_file.write_text("a,b\n1,2\n")
    assert "a | b" in load_sections(csv_file)[0].text


def test_pdf_docx_and_xlsx_loaders(tmp_path: Path) -> None:
    pdf = tmp_path / "a.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    with pdf.open("wb") as handle:
        writer.write(handle)
    assert load_sections(pdf)[0].page == 1

    docx = tmp_path / "a.docx"
    document = Document()
    document.add_paragraph("alpha document")
    document.save(docx)
    assert "alpha document" in load_sections(docx)[0].text

    xlsx = tmp_path / "a.xlsx"
    workbook = Workbook()
    workbook.active.append(["alpha", "payment"])
    workbook.save(xlsx)
    assert "alpha | payment" in load_sections(xlsx)[0].text


def test_ingestion_deduplicates_and_searches(application, tmp_path: Path) -> None:
    path = tmp_path / "alpha.md"
    path.write_text("alpha payment architecture " * 100)
    first = application.ingestion.ingest_file(path, "docs")
    second = application.ingestion.ingest_file(path, "docs")
    assert first is not None
    assert second is None
    assert application.state.document_count("docs") == 1
    hits = application.vectors.search("docs", application.model.embed(["alpha payment"])[0], 3)
    assert hits and hits[0].source == str(path)


def test_ingest_directory_and_missing_paths(application, tmp_path: Path) -> None:
    (tmp_path / "one.txt").write_text("alpha")
    (tmp_path / "ignored.bin").write_bytes(b"x")
    assert len(application.ingestion.ingest_path(tmp_path, "docs")) == 1
    with pytest.raises(FileNotFoundError):
        application.ingestion.ingest_path(tmp_path / "missing", "docs")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError):
        application.ingestion.ingest_path(empty, "docs")


def test_memory_store_delete() -> None:
    store = MemoryVectorStore()
    chunk = Chunk(
        id="c",
        document_id="00000000-0000-0000-0000-000000000000",
        library="docs",
        source="s",
        text="alpha",
        ordinal=0,
    )
    store.add([chunk], [[1, 0, 0, 0]])
    store.delete_document(chunk.document_id)
    assert store.rows == []
    store.add([chunk], [[1, 0, 0, 0]])
    store.delete_library("docs")
    assert store.rows == []
