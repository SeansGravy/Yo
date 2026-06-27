from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from yo_agent import cli
from yo_agent.config import Settings

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(cli.app, ["--version"])
    assert result.exit_code == 0
    assert "1.0.0" in result.output


def test_init(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path / "data", config_file=tmp_path / "config.toml")
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    result = runner.invoke(cli.app, ["init"])
    assert result.exit_code == 0
    assert settings.config_file.exists()


def test_library_commands(application, monkeypatch) -> None:
    monkeypatch.setattr(cli, "_application", lambda: application)
    assert runner.invoke(cli.app, ["library", "create", "docs"]).exit_code == 0
    listed = runner.invoke(cli.app, ["library", "list", "--json"])
    assert listed.exit_code == 0 and '"docs"' in listed.output
    refused = runner.invoke(cli.app, ["library", "delete", "docs"])
    assert refused.exit_code != 0
    deleted = runner.invoke(cli.app, ["library", "delete", "docs", "--yes"])
    assert deleted.exit_code == 0


def test_ingest_ask_research_and_runs(application, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(cli, "_application", lambda: application)
    source = tmp_path / "alpha.md"
    source.write_text("alpha payment evidence " * 100)
    ingested = runner.invoke(cli.app, ["ingest", str(source), "--library", "docs", "--json"])
    assert ingested.exit_code == 0 and "chunks" not in ingested.output
    asked = runner.invoke(cli.app, ["ask", "alpha payment", "--library", "docs", "--json"])
    assert asked.exit_code == 0 and '"state":"complete"' in asked.output.replace(" ", "")
    researched = runner.invoke(cli.app, ["research", "alpha payment", "--library", "docs"])
    assert researched.exit_code == 0 and "Execution trace" in researched.output
    run_id = application.state.connection.execute("SELECT id FROM runs LIMIT 1").fetchone()[0]
    shown = runner.invoke(cli.app, ["runs", "show", run_id, "--json"])
    assert shown.exit_code == 0
    assert runner.invoke(cli.app, ["runs", "show", "missing"]).exit_code != 0


def test_doctor_success_and_failure(application, monkeypatch) -> None:
    monkeypatch.setattr(cli, "_application", lambda: application)
    monkeypatch.setattr(cli, "load_settings", lambda: application.settings)
    assert runner.invoke(cli.app, ["doctor", "--json"]).exit_code == 1
    application.settings.chat_model = application.model.model
    application.settings.embedding_model = application.model.model
    assert runner.invoke(cli.app, ["doctor", "--json"]).exit_code == 0


def test_migrate_command(application, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(cli, "_application", lambda: application)
    monkeypatch.setattr(
        cli,
        "migrate_legacy",
        lambda path, app: {"source": str(path), "documents_imported": 1},
    )
    result = runner.invoke(cli.app, ["migrate", "--data-dir", str(tmp_path), "--json"])
    assert result.exit_code == 0 and "documents_imported" in result.output
