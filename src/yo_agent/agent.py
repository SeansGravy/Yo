"""Bounded evidence-research state machine."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Callable

from .config import Settings
from .models import (
    Citation,
    EvidenceAssessment,
    GroundingAssessment,
    ResearchPlan,
    ResearchResult,
    RunState,
    SearchHit,
    TraceEvent,
    utc_now,
)
from .ollama_client import ModelClient
from .state import StateStore
from .vector_store import VectorStore, validate_library

_CITATION = re.compile(r"\[S(\d+)]")


class EvidenceAgent:
    def __init__(
        self,
        settings: Settings,
        state: StateStore,
        vectors: VectorStore,
        model: ModelClient,
        on_event: Callable[[TraceEvent], None] | None = None,
    ) -> None:
        self.settings = settings
        self.state = state
        self.vectors = vectors
        self.model = model
        self.on_event = on_event

    def ask(self, question: str, library: str) -> ResearchResult:
        return self._run(question, library, research=False)

    def research(self, question: str, library: str) -> ResearchResult:
        return self._run(question, library, research=True)

    def _run(self, question: str, library: str, *, research: bool) -> ResearchResult:
        question = question.strip()
        if not question:
            raise ValueError("question cannot be empty")
        library = validate_library(library)
        if library not in self.state.list_libraries():
            raise ValueError(f"library does not exist: {library}")

        run_id = str(uuid.uuid4())
        created_at = utc_now()
        events: list[TraceEvent] = []

        def record(
            state: RunState, action: str, summary: str, started: float, **metadata: object
        ) -> None:
            event = TraceEvent(
                sequence=len(events) + 1,
                state=state,
                action=action,
                summary=summary,
                duration_ms=int((time.perf_counter() - started) * 1000),
                metadata=dict(metadata),
            )
            events.append(event)
            if self.on_event:
                self.on_event(event)

        try:
            started = time.perf_counter()
            if research:
                plan = self.model.structured(
                    "You plan private-document research. Return concise subquestions only.",
                    f"Question: {question}",
                    ResearchPlan,
                )
            else:
                plan = ResearchPlan(subquestions=[question])
            subquestions = plan.subquestions[: self.settings.max_steps]
            record(
                RunState.plan,
                "create_plan",
                f"Planned {len(subquestions)} retrieval queries",
                started,
            )

            hits: dict[str, SearchHit] = {}
            refinements = 0
            assessment_sufficient: bool | None = None
            while True:
                started = time.perf_counter()
                for query in subquestions:
                    vector = self.model.embed([query])[0]
                    for hit in self.vectors.search(
                        library, vector, self.settings.top_k, query=query
                    ):
                        if hit.score < self.settings.min_score:
                            continue
                        previous = hits.get(hit.id)
                        if previous is None or hit.score > previous.score:
                            hits[hit.id] = hit
                record(
                    RunState.retrieve,
                    "search_library",
                    f"Retrieved {len(hits)} unique evidence chunks",
                    started,
                    query_count=len(subquestions),
                )
                if not research or not hits:
                    break

                started = time.perf_counter()
                assessment = self.model.structured(
                    "Assess whether evidence can answer the question. Do not invent facts.",
                    _assessment_prompt(question, list(hits.values())),
                    EvidenceAssessment,
                )
                assessment_sufficient = assessment.sufficient
                record(
                    RunState.assess,
                    "assess_coverage",
                    "Evidence sufficient" if assessment.sufficient else "Evidence gaps remain",
                    started,
                    gaps=assessment.gaps,
                )
                if assessment.sufficient or refinements >= self.settings.max_refinements:
                    break
                started = time.perf_counter()
                refined = self.model.structured(
                    "Create retrieval queries that address only the listed evidence gaps.",
                    f"Question: {question}\nGaps: {assessment.gaps}",
                    ResearchPlan,
                )
                subquestions = refined.subquestions[: self.settings.max_steps]
                refinements += 1
                record(
                    RunState.refine,
                    "refine_queries",
                    f"Added refinement round {refinements}",
                    started,
                )

            if research and assessment_sufficient is False:
                hits.clear()

            citations = _citations(list(hits.values()))
            if not citations:
                answer = "I could not find enough evidence in this library to answer the question."
            else:
                started = time.perf_counter()
                answer = self.model.complete(
                    "Answer only from the numbered evidence. Cite claims with [S#]. "
                    "If evidence is insufficient, say so explicitly.",
                    _synthesis_prompt(question, citations),
                )
                record(
                    RunState.synthesize,
                    "compose_answer",
                    "Composed an evidence-backed answer",
                    started,
                )

                started = time.perf_counter()
                valid, reason = validate_citations(answer, len(citations))
                grounding = self.model.structured(
                    "Verify every factual claim against the numbered evidence. Be strict.",
                    _grounding_prompt(answer, citations),
                    GroundingAssessment,
                )
                if not grounding.valid:
                    valid = False
                    reason = "unsupported claims: " + "; ".join(grounding.unsupported_claims)
                if not valid:
                    answer = self.model.complete(
                        "Repair unsupported claims and citation markers. "
                        "Use only supplied evidence.",
                        _synthesis_prompt(question, citations)
                        + f"\n\nDraft:\n{answer}\nProblem: {reason}",
                    )
                    valid, reason = validate_citations(answer, len(citations))
                    if valid:
                        grounding = self.model.structured(
                            "Verify every factual claim against the numbered evidence. Be strict.",
                            _grounding_prompt(answer, citations),
                            GroundingAssessment,
                        )
                        valid = grounding.valid
                record(
                    RunState.validate,
                    "validate_citations",
                    "Citation validation passed" if valid else "Citation validation failed",
                    started,
                )
                if not valid:
                    answer = _evidence_summary(citations)

                used_citations = {f"S{value}" for value in _CITATION.findall(answer)}
                citations = [item for item in citations if item.id in used_citations]

            result = ResearchResult(
                run_id=run_id,
                question=question,
                library=library,
                state=RunState.complete,
                answer=answer,
                citations=citations,
                trace=events,
                model=self.model.model,
                created_at=created_at,
                completed_at=utc_now(),
            )
        except Exception as exc:
            record(
                RunState.failed, "abort", f"Run failed: {type(exc).__name__}", time.perf_counter()
            )
            result = ResearchResult(
                run_id=run_id,
                question=question,
                library=library,
                state=RunState.failed,
                answer=f"Research failed: {exc}",
                citations=[],
                trace=events,
                model=self.model.model,
                created_at=created_at,
                completed_at=utc_now(),
            )
        self.state.save_run(result)
        return result


def validate_citations(answer: str, available: int | set[str]) -> tuple[bool, str]:
    references = {f"S{value}" for value in _CITATION.findall(answer)}
    allowed = (
        {f"S{value}" for value in range(1, available + 1)}
        if isinstance(available, int)
        else available
    )
    if allowed and not references:
        return False, "answer contains no citation markers"
    invalid = sorted(references - allowed)
    if invalid:
        return False, f"unknown citation markers: {invalid}"
    return True, ""


def _citations(hits: list[SearchHit]) -> list[Citation]:
    ranked = sorted(hits, key=lambda hit: hit.score, reverse=True)
    return [
        Citation(
            id=f"S{index}",
            document_id=hit.document_id,
            source=hit.source,
            excerpt=" ".join(hit.text.split())[:320],
            page=hit.page,
            score=round(hit.score, 4),
        )
        for index, hit in enumerate(ranked, start=1)
    ]


def _assessment_prompt(question: str, hits: list[SearchHit]) -> str:
    excerpts = "\n".join(f"- {hit.text[:400]}" for hit in hits[:12])
    return f"Question: {question}\nEvidence:\n{excerpts}"


def _synthesis_prompt(question: str, citations: list[Citation]) -> str:
    evidence = "\n\n".join(
        f"[{citation.id}] {citation.source}"
        + (f" page {citation.page}" if citation.page else "")
        + f"\n{citation.excerpt}"
        for citation in citations
    )
    return f"Question: {question}\n\nEvidence:\n{evidence}"


def _evidence_summary(citations: list[Citation]) -> str:
    lines = ["I could not produce a citation-valid answer. Relevant evidence:"]
    lines.extend(f"- [{citation.id}] {citation.excerpt}" for citation in citations[:5])
    return "\n".join(lines)


def _grounding_prompt(answer: str, citations: list[Citation]) -> str:
    evidence = "\n".join(f"[{item.id}] {item.excerpt}" for item in citations)
    return f"Evidence:\n{evidence}\n\nAnswer:\n{answer}"
