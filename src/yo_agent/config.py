"""Application configuration with XDG-compatible defaults."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

from platformdirs import user_config_dir, user_data_dir
from pydantic import BaseModel, Field


class Settings(BaseModel):
    data_dir: Path = Field(default_factory=lambda: Path(user_data_dir("yo-local-agent")))
    config_file: Path = Field(
        default_factory=lambda: Path(user_config_dir("yo-local-agent")) / "config.toml"
    )
    chat_model: str = "llama3:latest"
    embedding_model: str = "nomic-embed-text:latest"
    ollama_url: str = "http://127.0.0.1:11434"
    max_steps: int = Field(default=4, ge=1, le=8)
    max_refinements: int = Field(default=2, ge=0, le=4)
    top_k: int = Field(default=6, ge=1, le=20)
    min_score: float = Field(default=0.25, ge=-1, le=1)

    @property
    def milvus_path(self) -> Path:
        return self.data_dir / "vectors.db"

    @property
    def state_path(self) -> Path:
        return self.data_dir / "state.db"


def load_settings(config_file: Path | None = None) -> Settings:
    candidate = config_file or Path(
        os.environ.get(
            "YO_AGENT_CONFIG",
            Path(user_config_dir("yo-local-agent")) / "config.toml",
        )
    )
    values: dict[str, object] = {"config_file": candidate}
    if candidate.exists():
        with candidate.open("rb") as handle:
            values.update(tomllib.load(handle))
    env_map = {
        "YO_AGENT_DATA_DIR": "data_dir",
        "YO_AGENT_CHAT_MODEL": "chat_model",
        "YO_AGENT_EMBEDDING_MODEL": "embedding_model",
        "YO_AGENT_OLLAMA_URL": "ollama_url",
    }
    for env_name, field_name in env_map.items():
        if value := os.environ.get(env_name):
            values[field_name] = value
    return Settings.model_validate(values)


def write_default_config(settings: Settings, *, force: bool = False) -> Path:
    path = settings.config_file
    if path.exists() and not force:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                f'chat_model = "{settings.chat_model}"',
                f'embedding_model = "{settings.embedding_model}"',
                f'ollama_url = "{settings.ollama_url}"',
                f"max_steps = {settings.max_steps}",
                f"max_refinements = {settings.max_refinements}",
                f"top_k = {settings.top_k}",
                f"min_score = {settings.min_score}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path
