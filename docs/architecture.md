# Architecture

Yo separates orchestration from persistence and model infrastructure.

```text
CLI / FastAPI
     |
Application services
     |-- Ingestion -> loaders -> chunks -> Ollama embeddings -> Milvus Lite
     |-- EvidenceAgent -> planner -> retrieval -> assessment -> synthesis -> validation
     `-- StateStore -> libraries, documents, run results, trace metadata (SQLite)
```

## Boundaries

- `StateStore` owns metadata and complete run results.
- `VectorStore` owns searchable chunk text and vectors.
- `ModelClient` owns embedding, completion, and validated structured output.
- `EvidenceAgent` depends only on those interfaces and has no filesystem, network, or shell tools.
- The browser and CLI call the same application services.

## Research State Machine

Research creates one to five subquestions, retrieves six chunks per question, deduplicates evidence,
and asks the model whether material gaps remain. It can refine queries twice. Synthesis receives only
numbered evidence. Validation rejects missing or unknown markers and permits one repair pass.

The trace intentionally records operational events rather than chain-of-thought.

## Local State

Configuration follows XDG conventions under `~/.config/yo-local-agent`. Metadata and vectors live
under the platform data directory. Changing embedding models requires a new data directory or a
full migration because vectors from different models are not comparable.
