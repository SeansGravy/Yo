"""SQLite metadata and trace persistence."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import DocumentRecord, ResearchResult, TraceEvent, utc_now


class StateStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS libraries (
                name TEXT PRIMARY KEY,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                library TEXT NOT NULL REFERENCES libraries(name) ON DELETE CASCADE,
                source TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                media_type TEXT NOT NULL,
                chunk_count INTEGER NOT NULL,
                ingested_at TEXT NOT NULL,
                UNIQUE(library, sha256)
            );
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY,
                library TEXT NOT NULL,
                question TEXT NOT NULL,
                state TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                completed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def create_library(self, name: str) -> bool:
        cursor = self.connection.execute(
            "INSERT OR IGNORE INTO libraries(name, created_at) VALUES (?, ?)",
            (name, utc_now().isoformat()),
        )
        self.connection.commit()
        return cursor.rowcount > 0

    def list_libraries(self) -> list[str]:
        rows = self.connection.execute("SELECT name FROM libraries ORDER BY name").fetchall()
        return [str(row["name"]) for row in rows]

    def delete_library(self, name: str) -> bool:
        cursor = self.connection.execute("DELETE FROM libraries WHERE name = ?", (name,))
        self.connection.commit()
        return cursor.rowcount > 0

    def has_document(self, library: str, sha256: str) -> bool:
        row = self.connection.execute(
            "SELECT 1 FROM documents WHERE library = ? AND sha256 = ?",
            (library, sha256),
        ).fetchone()
        return row is not None

    def add_document(self, document: DocumentRecord) -> None:
        self.create_library(document.library)
        self.connection.execute(
            """INSERT INTO documents
               (id, library, source, sha256, media_type, chunk_count, ingested_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                document.id,
                document.library,
                document.source,
                document.sha256,
                document.media_type,
                document.chunk_count,
                document.ingested_at.isoformat(),
            ),
        )
        self.connection.commit()

    def remove_document(self, document_id: str) -> None:
        self.connection.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        self.connection.commit()

    def document_count(self, library: str) -> int:
        row = self.connection.execute(
            "SELECT COUNT(*) AS count FROM documents WHERE library = ?", (library,)
        ).fetchone()
        return int(row["count"] if row else 0)

    def save_run(self, result: ResearchResult) -> None:
        self.connection.execute(
            """INSERT OR REPLACE INTO runs
               (id, library, question, state, result_json, created_at, completed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                result.run_id,
                result.library,
                result.question,
                result.state.value,
                result.model_dump_json(),
                result.created_at.isoformat(),
                result.completed_at.isoformat() if result.completed_at else None,
            ),
        )
        self.connection.commit()

    def get_run(self, run_id: str) -> ResearchResult | None:
        row = self.connection.execute(
            "SELECT result_json FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
        return ResearchResult.model_validate_json(row["result_json"]) if row else None

    def set_metadata(self, key: str, value: str) -> None:
        self.connection.execute(
            "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)", (key, value)
        )
        self.connection.commit()

    def get_metadata(self, key: str) -> str | None:
        row = self.connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else None

    @staticmethod
    def trace_json(events: list[TraceEvent]) -> str:
        return json.dumps([event.model_dump(mode="json") for event in events])
