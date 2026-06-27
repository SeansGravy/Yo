from __future__ import annotations

from pathlib import Path

import pytest

from yo_agent.agent import EvidenceAgent
from yo_agent.application import Application
from yo_agent.config import Settings
from yo_agent.ingestion import IngestionService
from yo_agent.ollama_client import DeterministicModelClient
from yo_agent.state import StateStore
from yo_agent.vector_store import MemoryVectorStore


@pytest.fixture
def application(tmp_path: Path) -> Application:
    settings = Settings(
        data_dir=tmp_path / "data",
        config_file=tmp_path / "config.toml",
        min_score=0.1,
    )
    state = StateStore(settings.state_path)
    vectors = MemoryVectorStore()
    model = DeterministicModelClient()
    ingestion = IngestionService(state, vectors, model)
    agent = EvidenceAgent(settings, state, vectors, model)
    return Application(settings, state, vectors, model, ingestion, agent)


@pytest.fixture
def populated(application: Application, tmp_path: Path) -> Application:
    source = tmp_path / "payments.md"
    source.write_text(
        "Alpha payment service owns checkout. The ledger records every payment. " * 30,
        encoding="utf-8",
    )
    application.ingestion.ingest_file(source, "engineering")
    return application
