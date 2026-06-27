from __future__ import annotations

from pathlib import Path

import pytest

from yo_agent.application import Application
from yo_agent.config import Settings
from yo_agent.migration import migrate_legacy
from yo_agent.models import Chunk, ResearchPlan
from yo_agent.ollama_client import DeterministicModelClient, OllamaModelClient
from yo_agent.state import StateStore
from yo_agent.vector_store import MemoryVectorStore, MilvusVectorStore


class FakeOllama:
    def __init__(self) -> None:
        self.calls = 0

    def embed(self, **kwargs):
        return {"embeddings": [[1, 2] for _ in kwargs["input"]]}

    def chat(self, **kwargs):
        self.calls += 1
        content = (
            "not-json" if self.calls == 1 and kwargs.get("format") else '{"subquestions":["q"]}'
        )
        if not kwargs.get("format"):
            content = "answer"
        return {"message": {"content": content}}

    def list(self):
        return {"models": [{"model": "chat"}, {"model": "embed"}]}


def test_ollama_adapter_without_network() -> None:
    adapter = OllamaModelClient.__new__(OllamaModelClient)
    adapter.client = FakeOllama()
    adapter.model = "chat"
    adapter.embedding_model = "embed"
    assert adapter.embed(["a", "b"]) == [[1.0, 2.0], [1.0, 2.0]]
    assert adapter.complete("system", "prompt") == "answer"
    adapter.client.calls = 0
    assert adapter.structured("system", "prompt", ResearchPlan).subquestions == ["q"]
    assert adapter.available_models() == ["chat", "embed"]


def test_application_composition_and_embedding_guards(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", config_file=tmp_path / "config")
    state = StateStore(settings.state_path)
    vectors = MemoryVectorStore()
    model = DeterministicModelClient()
    app = Application.build(settings, state=state, vectors=vectors, model=model)
    assert app.agent.model is model
    state.set_metadata("embedding_dimension", "999")
    with pytest.raises(RuntimeError, match="dimension"):
        Application.build(settings, state=state, vectors=vectors, model=model)
    state.set_metadata("embedding_dimension", "4")
    state.set_metadata("embedding_model", "different")
    with pytest.raises(RuntimeError, match="embedding model"):
        Application.build(settings, state=state, vectors=vectors, model=model)


def test_real_milvus_vector_adapter(tmp_path: Path) -> None:
    path = tmp_path / "vectors.db"
    store = MilvusVectorStore(path, 4)
    chunk = Chunk(
        id="chunk-1",
        document_id="00000000-0000-0000-0000-000000000000",
        library="docs",
        source="alpha.md",
        text="alpha payment",
        ordinal=0,
    )
    store.add([chunk], [[1, 0, 0, 0]])
    store = MilvusVectorStore(path, 4)
    hits = store.search("docs", [1, 0, 0, 0], 2)
    assert hits[0].id == "chunk-1"
    store.delete_document(chunk.document_id)
    assert store.search("docs", [1, 0, 0, 0], 2) == []


def test_legacy_migration_uses_read_only_copy(application, tmp_path: Path, monkeypatch) -> None:
    legacy = tmp_path / "milvus_lite.db"
    legacy.write_bytes(b"legacy-placeholder")

    class FakeLegacyClient:
        def __init__(self, path: str) -> None:
            assert path != str(legacy)

        def list_collections(self):
            return ["ignore", "yo_research"]

        def query(self, *args, **kwargs):
            return [
                {"id": 1, "text": "alpha payment", "source": "notes.md"},
                {"id": 2, "text": "ledger evidence", "source": "notes.md"},
            ]

        def close(self):
            pass

    import pymilvus

    monkeypatch.setattr(pymilvus, "MilvusClient", FakeLegacyClient)
    report = migrate_legacy(tmp_path, application)
    assert report["documents_imported"] == 1
    assert report["chunks_imported"] == 2
    assert legacy.read_bytes() == b"legacy-placeholder"
    duplicate = migrate_legacy(tmp_path, application)
    assert duplicate["duplicates_skipped"] == 1


def test_legacy_missing_database(application, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        migrate_legacy(tmp_path, application)
