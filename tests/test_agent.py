from __future__ import annotations

from yo_agent.agent import EvidenceAgent, validate_citations
from yo_agent.models import GroundingAssessment, RunState
from yo_agent.ollama_client import DeterministicModelClient


def test_quick_answer_is_cited_and_persisted(populated) -> None:
    result = populated.agent.ask("Which service owns alpha payment checkout?", "engineering")
    assert result.state == RunState.complete
    assert "[S1]" in result.answer
    assert result.citations
    assert populated.state.get_run(result.run_id) == result
    assert [event.state for event in result.trace] == [
        RunState.plan,
        RunState.retrieve,
        RunState.synthesize,
        RunState.validate,
    ]


def test_research_records_assessment(populated) -> None:
    result = populated.agent.research("Explain alpha payment and ledger", "engineering")
    assert result.state == RunState.complete
    assert RunState.assess in {event.state for event in result.trace}


def test_unanswerable_question_refuses(populated) -> None:
    result = populated.agent.ask("What is epsilon astronomy?", "engineering")
    assert result.citations == []
    assert "not find enough evidence" in result.answer


def test_invalid_question_and_library(populated) -> None:
    for question, library in [("", "engineering"), ("hello", "missing")]:
        try:
            populated.agent.ask(question, library)
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError")


def test_failed_model_run_is_persisted(populated) -> None:
    class Broken(DeterministicModelClient):
        def complete(self, system: str, prompt: str) -> str:
            raise RuntimeError("offline")

    agent = EvidenceAgent(populated.settings, populated.state, populated.vectors, Broken())
    result = agent.ask("alpha payment", "engineering")
    assert result.state == RunState.failed
    assert "offline" in result.answer
    assert populated.state.get_run(result.run_id) is not None


def test_citation_validation() -> None:
    assert validate_citations("Claim [S1].", 2) == (True, "")
    assert validate_citations("Claim.", 2)[0] is False
    assert validate_citations("Claim [S3].", 2)[0] is False


def test_invalid_citations_fall_back_to_evidence(populated) -> None:
    class InvalidCitation(DeterministicModelClient):
        def complete(self, system: str, prompt: str) -> str:
            return "Unsupported [S999]."

    agent = EvidenceAgent(populated.settings, populated.state, populated.vectors, InvalidCitation())
    result = agent.ask("alpha payment", "engineering")
    assert result.state == RunState.complete
    assert result.answer.startswith("I could not produce a citation-valid answer")


def test_unsupported_claims_fall_back_to_evidence(populated) -> None:
    class Ungrounded(DeterministicModelClient):
        def structured(self, system, prompt, schema):
            if schema is GroundingAssessment:
                return GroundingAssessment(valid=False, unsupported_claims=["invented claim"])
            return super().structured(system, prompt, schema)

    agent = EvidenceAgent(populated.settings, populated.state, populated.vectors, Ungrounded())
    result = agent.ask("alpha payment", "engineering")
    assert result.answer.startswith("I could not produce a citation-valid answer")
