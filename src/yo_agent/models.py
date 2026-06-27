"""Typed contracts shared by storage, agent, CLI, and API layers."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


class RunState(StrEnum):
    plan = "plan"
    retrieve = "retrieve"
    assess = "assess"
    refine = "refine"
    synthesize = "synthesize"
    validate = "validate"
    complete = "complete"
    failed = "failed"


class DocumentRecord(BaseModel):
    id: str
    library: str
    source: str
    sha256: str
    media_type: str
    chunk_count: int
    ingested_at: datetime = Field(default_factory=utc_now)


class Chunk(BaseModel):
    id: str
    document_id: str
    library: str
    source: str
    text: str
    ordinal: int
    page: int | None = None


class SearchHit(Chunk):
    score: float


class Citation(BaseModel):
    id: str
    document_id: str
    source: str
    excerpt: str
    page: int | None = None
    score: float


class ResearchPlan(BaseModel):
    subquestions: list[str] = Field(min_length=1, max_length=5)


class EvidenceAssessment(BaseModel):
    sufficient: bool
    gaps: list[str] = Field(default_factory=list, max_length=3)


class GroundingAssessment(BaseModel):
    valid: bool
    unsupported_claims: list[str] = Field(default_factory=list, max_length=5)


class TraceEvent(BaseModel):
    sequence: int
    state: RunState
    action: str
    summary: str
    duration_ms: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ResearchResult(BaseModel):
    run_id: str
    question: str
    library: str
    state: RunState
    answer: str
    citations: list[Citation]
    trace: list[TraceEvent]
    model: str
    created_at: datetime
    completed_at: datetime | None = None
