"""Composition root for production and test services."""

from __future__ import annotations

from dataclasses import dataclass

from .agent import EvidenceAgent
from .config import Settings, load_settings
from .ingestion import IngestionService
from .ollama_client import ModelClient, OllamaModelClient
from .state import StateStore
from .vector_store import MilvusVectorStore, VectorStore


@dataclass
class Application:
    settings: Settings
    state: StateStore
    vectors: VectorStore
    model: ModelClient
    ingestion: IngestionService
    agent: EvidenceAgent

    @classmethod
    def build(
        cls,
        settings: Settings | None = None,
        *,
        state: StateStore | None = None,
        vectors: VectorStore | None = None,
        model: ModelClient | None = None,
    ) -> Application:
        settings = settings or load_settings()
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        state = state or StateStore(settings.state_path)
        model = model or OllamaModelClient(
            settings.ollama_url, settings.chat_model, settings.embedding_model
        )
        dimension = len(model.embed(["embedding dimension probe"])[0])
        recorded_dimension = state.get_metadata("embedding_dimension")
        recorded_model = state.get_metadata("embedding_model")
        if recorded_dimension and int(recorded_dimension) != dimension:
            raise RuntimeError("embedding dimension differs from the existing vector database")
        if recorded_model and recorded_model != settings.embedding_model:
            raise RuntimeError(
                "embedding model differs from existing data; migrate into a new data directory"
            )
        state.set_metadata("embedding_dimension", str(dimension))
        state.set_metadata("embedding_model", settings.embedding_model)
        vectors = vectors or MilvusVectorStore(settings.milvus_path, dimension)
        ingestion = IngestionService(state, vectors, model)
        agent = EvidenceAgent(settings, state, vectors, model)
        return cls(settings, state, vectors, model, ingestion, agent)
