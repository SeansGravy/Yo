"""Deterministic retrieval and citation benchmark used by CI."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from yo_agent.agent import EvidenceAgent, validate_citations
from yo_agent.config import Settings
from yo_agent.ingestion import IngestionService
from yo_agent.ollama_client import DeterministicModelClient
from yo_agent.state import StateStore
from yo_agent.vector_store import MemoryVectorStore

ROOT = Path(__file__).parent


def run() -> dict[str, float | int]:
    questions = json.loads((ROOT / "questions.json").read_text())
    with tempfile.TemporaryDirectory(prefix="yo-eval-") as directory:
        settings = Settings(
            data_dir=Path(directory),
            config_file=Path(directory) / "config.toml",
            min_score=0.1,
        )
        state = StateStore(settings.state_path)
        vectors = MemoryVectorStore()
        model = DeterministicModelClient()
        ingestion = IngestionService(state, vectors, model)
        for source in sorted((ROOT / "corpus").glob("*.md")):
            ingestion.ingest_file(source, "benchmark", source_label=source.name)
        agent = EvidenceAgent(settings, state, vectors, model)

        relevant = [item for item in questions if item["source"]]
        reciprocal_ranks = []
        recalled = 0
        citation_valid = 0
        for item in relevant:
            query = model.embed([item["question"]])[0]
            hits = vectors.search("benchmark", query, 5)
            sources = [Path(hit.source).name for hit in hits]
            if item["source"] in sources:
                recalled += 1
                reciprocal_ranks.append(1 / (sources.index(item["source"]) + 1))
            else:
                reciprocal_ranks.append(0)
            result = agent.ask(item["question"], "benchmark")
            if validate_citations(result.answer, {item.id for item in result.citations})[0]:
                citation_valid += 1

        unsupported = [item for item in questions if not item["source"]]
        refused = sum(
            not agent.research(item["question"], "benchmark").citations for item in unsupported
        )
        metrics: dict[str, float | int] = {
            "questions": len(questions),
            "recall_at_5": round(recalled / len(relevant), 4),
            "mrr": round(sum(reciprocal_ranks) / len(reciprocal_ranks), 4),
            "citation_validity": round(citation_valid / len(relevant), 4),
            "unsupported_refusal_rate": round(refused / len(unsupported), 4),
        }
    thresholds = {
        "recall_at_5": 0.85,
        "mrr": 0.75,
        "citation_validity": 1.0,
        "unsupported_refusal_rate": 0.9,
    }
    failures = [name for name, threshold in thresholds.items() if metrics[name] < threshold]
    print(
        json.dumps({"metrics": metrics, "thresholds": thresholds, "failures": failures}, indent=2)
    )
    return metrics if not failures else {}


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
