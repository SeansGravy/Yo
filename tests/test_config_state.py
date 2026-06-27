from __future__ import annotations

from pathlib import Path

from yo_agent.config import Settings, load_settings, write_default_config
from yo_agent.models import ResearchResult, RunState, utc_now
from yo_agent.state import StateStore


def test_config_round_trip_and_environment(tmp_path: Path, monkeypatch) -> None:
    config = tmp_path / "config.toml"
    settings = Settings(data_dir=tmp_path / "data", config_file=config, top_k=9)
    assert write_default_config(settings) == config
    loaded = load_settings(config)
    assert loaded.top_k == 9
    assert loaded.chat_model == "llama3:latest"
    monkeypatch.setenv("YO_AGENT_CHAT_MODEL", "custom:model")
    assert load_settings(config).chat_model == "custom:model"


def test_write_config_does_not_replace_without_force(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('chat_model = "original"\n')
    settings = Settings(config_file=path)
    write_default_config(settings)
    assert "original" in path.read_text()


def test_state_library_document_and_run(application, tmp_path: Path) -> None:
    state: StateStore = application.state
    assert state.create_library("docs") is True
    assert state.create_library("docs") is False
    assert state.list_libraries() == ["docs"]
    result = ResearchResult(
        run_id="run-1",
        question="question",
        library="docs",
        state=RunState.complete,
        answer="answer",
        citations=[],
        trace=[],
        model="test",
        created_at=utc_now(),
        completed_at=utc_now(),
    )
    state.save_run(result)
    assert state.get_run("run-1") == result
    assert state.get_run("missing") is None
    state.set_metadata("key", "value")
    assert state.get_metadata("key") == "value"
    assert state.delete_library("docs") is True
    assert state.delete_library("docs") is False
