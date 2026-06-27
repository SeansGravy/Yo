"""Optional end-to-end evaluation against the configured local Ollama models."""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

from yo_agent.application import Application
from yo_agent.config import Settings

ROOT = Path(__file__).parent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    questions = json.loads((ROOT / "questions.json").read_text())[: args.limit]
    with tempfile.TemporaryDirectory(prefix="yo-live-eval-") as directory:
        settings = Settings(data_dir=Path(directory), config_file=Path(directory) / "config.toml")
        application = Application.build(settings)
        application.ingestion.ingest_path(ROOT / "corpus", "benchmark")
        started = time.perf_counter()
        results = [application.agent.research(item["question"], "benchmark") for item in questions]
        report = {
            "chat_model": settings.chat_model,
            "embedding_model": settings.embedding_model,
            "questions": len(results),
            "completed": sum(result.state.value == "complete" for result in results),
            "citation_valid": sum(bool(result.citations) for result in results),
            "duration_seconds": round(time.perf_counter() - started, 3),
        }
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
