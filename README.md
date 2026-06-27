# Yo Local Agent

Private-document research with local models, explicit evidence, and an auditable execution trace.

[![CI](https://github.com/SeansGravy/Yo/actions/workflows/ci.yml/badge.svg)](https://github.com/SeansGravy/Yo/actions/workflows/ci.yml)
[![Security](https://github.com/SeansGravy/Yo/actions/workflows/security.yml/badge.svg)](https://github.com/SeansGravy/Yo/actions/workflows/security.yml)

Yo ingests local documents into Milvus Lite, uses Ollama for embeddings and generation, and answers
with citations that map back to retrieved evidence. Research mode runs a bounded state machine:

```text
PLAN -> RETRIEVE -> ASSESS -> REFINE -> SYNTHESIZE -> VALIDATE -> COMPLETE
```

It does not expose a shell, browse the web, restart services, or execute arbitrary tools.

![Yo Local Agent browser interface](docs/yo-ui.png)

## Install

Requirements: Python 3.11 or 3.12, macOS or Linux, and [Ollama](https://ollama.com/).

```bash
pipx install yo-local-agent
ollama pull llama3
ollama pull nomic-embed-text
yo-local-agent init
yo-local-agent doctor
```

Until the first PyPI release, install directly from GitHub:

```bash
pipx install git+https://github.com/SeansGravy/Yo.git
```

## Use

```bash
yo-local-agent library create research
yo-local-agent ingest ./documents --library research
yo-local-agent ask "What is the rollback procedure?" --library research
yo-local-agent research "Compare the proposed architectures" --library research
yo-local-agent serve  # http://127.0.0.1:8000
```

`ask` performs one retrieval and synthesis pass. `research` plans subquestions, checks evidence
coverage, performs at most two refinement rounds, validates every citation marker, and records the
run. Pass `--json` to operational commands for machine-readable output.

## Evidence Contract

- Every returned citation uses a stable marker such as `[S1]`.
- Unknown citation markers fail validation and receive one repair attempt.
- If repair fails, Yo returns the retrieved evidence instead of presenting an unsupported answer.
- Trace records contain state changes, queries, source identifiers, timing, and model names, but no
  hidden reasoning or complete prompts.
- Documents and model requests remain on the machine. The web server binds only to `127.0.0.1`.

## Supported Documents

Text, Markdown, common source files, JSON, YAML, CSV, PDF, DOCX, and XLSX. Web uploads are limited
to 25 MB per file. Duplicate documents are skipped by SHA-256 content hash.

## Evaluation

The deterministic benchmark gates retrieval quality and citation behavior without network access:

```bash
python evals/run_eval.py
```

Acceptance thresholds are recall@5 >= 0.85, MRR >= 0.75, citation validity 100%, and refusal rate
for unsupported questions >= 90%. Live Ollama evaluation is available through
`python evals/run_live.py --limit 10`.

## Development

```bash
uv sync --all-extras
uv run ruff check src tests evals
uv run ruff format --check src tests evals
uv run mypy src/yo_agent
uv run pytest
uv run python -m build
```

See [architecture](docs/architecture.md), [legacy migration](docs/migration.md),
[security policy](SECURITY.md), and [contributing guide](CONTRIBUTING.md).

## Status

Version 1.0 is a clean-break replacement for the original experimental Yo repository. The original
history remains available in Git; legacy local knowledge bases can be imported read-only.

Apache-2.0 licensed.
