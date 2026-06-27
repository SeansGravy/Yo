"""Typer command-line interface for Yo Local Agent."""

from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .application import Application
from .config import load_settings, write_default_config
from .migration import migrate_legacy
from .vector_store import validate_library

app = typer.Typer(
    no_args_is_help=True,
    invoke_without_command=True,
    help="Private, evidence-backed research with local models.",
)
library_app = typer.Typer(no_args_is_help=True, help="Manage document libraries.")
runs_app = typer.Typer(no_args_is_help=True, help="Inspect research runs.")
app.add_typer(library_app, name="library")
app.add_typer(runs_app, name="runs")
console = Console()


def _application() -> Application:
    return Application.build()


def _emit(value: object, as_json: bool) -> None:
    if as_json:
        if hasattr(value, "model_dump_json"):
            console.print_json(value.model_dump_json())
        else:
            console.print_json(json.dumps(value, default=str))
    else:
        console.print(value)


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", help="Print version.", is_eager=True)
    ] = False,
) -> None:
    if version:
        console.print(__version__)
        raise typer.Exit()


@app.command()
def init(
    force: Annotated[bool, typer.Option(help="Replace an existing config file.")] = False,
) -> None:
    settings = load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    path = write_default_config(settings, force=force)
    console.print(f"Configuration: {path}")
    console.print(f"Data: {settings.data_dir}")


@app.command()
def doctor(as_json: Annotated[bool, typer.Option("--json")] = False) -> None:
    settings = load_settings()
    report: dict[str, object] = {
        "platform": platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "config_exists": settings.config_file.exists(),
        "data_dir": str(settings.data_dir),
        "ollama_url": settings.ollama_url,
        "required_models": [settings.chat_model, settings.embedding_model],
    }
    try:
        application = _application()
        available = application.model.available_models()
        report["available_models"] = available
        report["missing_models"] = [
            model
            for model in (settings.chat_model, settings.embedding_model)
            if model not in available
        ]
        report["status"] = "ok" if not report["missing_models"] else "missing-models"
    except Exception as exc:
        report["status"] = "error"
        report["error"] = str(exc)
    _emit(report, as_json)
    if report["status"] != "ok":
        raise typer.Exit(1)


@library_app.command("create")
def library_create(name: str) -> None:
    name = validate_library(name)
    created = _application().state.create_library(name)
    console.print(f"{'Created' if created else 'Already exists'}: {name}")


@library_app.command("list")
def library_list(as_json: Annotated[bool, typer.Option("--json")] = False) -> None:
    application = _application()
    rows = [
        {"name": name, "documents": application.state.document_count(name)}
        for name in application.state.list_libraries()
    ]
    if as_json:
        _emit(rows, True)
        return
    table = Table("Library", "Documents")
    for row in rows:
        table.add_row(str(row["name"]), str(row["documents"]))
    console.print(table)


@library_app.command("delete")
def library_delete(
    name: str,
    yes: Annotated[bool, typer.Option("--yes", help="Confirm destructive deletion.")] = False,
) -> None:
    name = validate_library(name)
    if not yes:
        raise typer.BadParameter("pass --yes to delete a library")
    application = _application()
    application.vectors.delete_library(name)
    deleted = application.state.delete_library(name)
    console.print(f"{'Deleted' if deleted else 'Not found'}: {name}")


@app.command()
def ingest(
    path: Path,
    library: Annotated[str, typer.Option("--library", "-l")],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    records = _application().ingestion.ingest_path(path, library)
    payload = [record.model_dump(mode="json") for record in records]
    _emit(payload if as_json else f"Ingested {len(records)} new documents", as_json)


def _run(question: str, library: str, research: bool, as_json: bool) -> None:
    application = _application()
    result = (
        application.agent.research(question, library)
        if research
        else application.agent.ask(question, library)
    )
    if as_json:
        _emit(result, True)
        return
    console.print(f"\n[bold]{result.answer}[/bold]\n")
    for citation in result.citations:
        page = f" page {citation.page}" if citation.page else ""
        console.print(f"[{citation.id}] {citation.source}{page}")
    if research:
        console.print("\n[dim]Execution trace[/dim]")
        for event in result.trace:
            console.print(
                f"{event.sequence}. {event.state.value}: {event.summary} ({event.duration_ms}ms)"
            )


@app.command()
def ask(
    question: str,
    library: Annotated[str, typer.Option("--library", "-l")],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    _run(question, library, False, as_json)


@app.command()
def research(
    question: str,
    library: Annotated[str, typer.Option("--library", "-l")],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    _run(question, library, True, as_json)


@runs_app.command("show")
def runs_show(run_id: str, as_json: Annotated[bool, typer.Option("--json")] = False) -> None:
    result = _application().state.get_run(run_id)
    if result is None:
        raise typer.BadParameter(f"run not found: {run_id}")
    _emit(result if as_json else result.answer, as_json)


@app.command("migrate")
def migrate(
    data_dir: Annotated[Path, typer.Option("--data-dir", exists=True, file_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    report = migrate_legacy(data_dir, _application())
    _emit(report, as_json)


@app.command()
def serve(
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8000,
) -> None:
    import uvicorn

    uvicorn.run("yo_agent.api:app", host="127.0.0.1", port=port, reload=False)
