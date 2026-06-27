# Contributing

Use Python 3.11 or 3.12 and `uv sync --all-extras`.

Before opening a pull request, run:

```bash
uv run ruff check src tests evals
uv run ruff format --check src tests evals
uv run mypy src/yo_agent
uv run pytest
uv run python evals/run_eval.py
uv run python -m build
```

Changes to the agent state machine must include tests for failure, refusal, trace, and citation
behavior. Changes to retrieval must include deterministic benchmark results. Never add generated
databases, local documents, prompts containing private data, model weights, or credentials.
