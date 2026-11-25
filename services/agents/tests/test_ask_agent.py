"""The `ask` agent through its public seam: `ResearchAgent.start` / `ResearchAgent.resume` (design §8)."""

import json

import pytest
import yaml
from langgraph.checkpoint.memory import InMemorySaver

from agents.graph import ResearchAgent
from researchcore.answering import Answerer
from researchcore.indexing import EmbeddedChunk, Hit
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.ports import Completion, LLMOutputError
from researchcore.research.ask import AskSteps
from researchcore.research.audit import FactAuditor
from researchcore.retrieval.vector import VectorRetriever, as_evidence
from researchcore.testing import (
    FakeClock,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeNoteWriter,
    FakeVectorStore,
    ScriptedLLM,
)

QUESTION = "What is Neo4j?"
TEXT = "Neo4j is a graph database."


def answer(*claims):
    """The answerer's JSON: each claim is (text, [citation numbers])."""
    return json.dumps(
        {
            "insufficient_evidence": not claims,
            "claims": [{"text": text, "citations": cites} for text, cites in claims],
        }
    )


SUPPORTED = json.dumps({"supported": True, "reason": "the text says so"})
UNSUPPORTED = json.dumps({"supported": False, "reason": "not in the text"})


def chunk(cid, note, heading, text):
    return EmbeddedChunk(cid, f"{note}#{heading}", note, heading, "h", text, (1.0,) * FakeEmbedder.dim)


class GatewayDown(RuntimeError):
    """Stands for the gateway's `GatewayUnavailable`: any exception out of a node must keep the thread."""


class Recording:
    """A retriever that remembers the queries it was asked.

    `stale_once` makes the next answer outdated; `script` maps a query to the chunk ids it finds.
    """

    name = "vector"

    def __init__(self, inner, vectors):
        self.inner, self.vectors, self.queries, self.stale_once, self.script = inner, vectors, [], False, {}

    def retrieve(self, question):
        self.queries.append(question)
        if question in self.script:
            hits = [self.vectors.chunks[i] for i in self.script[question]]
            return [as_evidence(Hit(c.id, c.note_path, c.heading_path, c.text, 1.0)) for c in hits]
        found = self.inner.retrieve(question)
        if self.stale_once:
            self.stale_once = False
            found = [e.model_copy(update={"content_hash": "0" * 64}) for e in found]
        return found


class World:
    """An index with one note, a scripted gateway and the agent wired over fakes and an in-memory saver."""

    def __init__(self, *replies, chunks=None):
        self.vectors = FakeVectorStore()
        self.vectors.upsert(chunks or [chunk("c1", "A.md", "Intro", TEXT)])
        self.llm = ScriptedLLM(*replies)
        gateway = VaultAwareLLM(self.llm, CloudPolicy(consent=True))
        self.retriever = Recording(VectorRetriever(self.vectors, FakeEmbedder()), self.vectors)
        query = FakeGraphQuery(FakeGraphStore(), self.vectors)
        steps = AskSteps(
            self.retriever,
            Answerer(gateway, "smart"),
            FactAuditor(query, gateway, "judge"),
            FakeClock(1_800_000_000.0),
            llm=gateway,
        )
        self.writer = FakeNoteWriter("Research")
        self.agent = ResearchAgent(steps, self.writer, InMemorySaver(), "Research")


def test_req_48_start_reaches_approval_with_cited_claims():
    w = World(answer((TEXT, [1])), SUPPORTED)

    outcome = w.agent.start(QUESTION)

    assert outcome.status == "awaiting_approval"
    assert outcome.thread_id
    assert TEXT in outcome.note
    assert "[[A#Intro]]" in outcome.note
    assert outcome.planned_path == "Research/2027-01-15 what is neo4j.md"
    assert w.writer.notes == {}


def test_req_53_reject_writes_nothing():
    w = World(answer((TEXT, [1])), SUPPORTED)
    thread_id = w.agent.start(QUESTION).thread_id

    outcome = w.agent.resume(thread_id, approved=False)

    assert outcome.status == "rejected"
    assert outcome.written_path is None
    assert w.writer.notes == {}


def test_req_53_approve_writes_one_note():
    w = World(answer((TEXT, [1])), SUPPORTED)
    thread_id = w.agent.start(QUESTION).thread_id

    outcome = w.agent.resume(thread_id, approved=True)

    assert outcome.status == "written"
    assert outcome.written_path == "Research/2027-01-15 what is neo4j.md"
    assert list(w.writer.notes) == ["2027-01-15 what is neo4j.md"]


def test_req_55_note_has_frontmatter_and_req_08_every_claim_cites_a_heading_link():
    w = World(answer((TEXT, [1])), SUPPORTED)
    thread_id = w.agent.start('What is "Neo4j": a DB?').thread_id

    w.agent.resume(thread_id, approved=True)

    (text,) = w.writer.notes.values()
    front, body = text.removeprefix("---\n").split("\n---\n", 1)
    meta = yaml.safe_load(front)
    assert meta["question"] == 'What is "Neo4j": a DB?'
    assert meta["thread_id"] == thread_id
    assert meta["tags"] == ["research-agent"]
    assert meta["confidence"] == "high"
    assert meta["models"] == ["gemma-4-31b-it"]
    assert meta["retrieval_mode"] == "local"
    assert f"{TEXT} [[A#Intro]]" in body


def test_req_50_unsupported_claim_triggers_targeted_retrieval_and_redraft():
    w = World(answer(("Neo4j is a SQL database.", [1])), UNSUPPORTED, answer((TEXT, [1])), SUPPORTED)

    outcome = w.agent.start(QUESTION)

    assert w.retriever.queries == [QUESTION, "Neo4j is a SQL database."]
    assert len(w.llm.calls) == 4
    assert TEXT in outcome.note
    assert "SQL" not in outcome.note
    assert "Removed claims" not in outcome.note


def test_req_50_stale_citation_triggers_targeted_retrieval_without_a_judge_call():
    w = World(answer((TEXT, [1])), answer((TEXT, [1])), SUPPORTED)
    w.retriever.stale_once = True

    outcome = w.agent.start(QUESTION)

    assert w.retriever.queries == [QUESTION, TEXT]
    assert len(w.llm.calls) == 3  # the stale claim was never judged
    assert "Removed claims" not in outcome.note


def test_req_51_unsupported_claim_is_removed_after_max_iterations_and_the_note_is_degraded():
    claim = ("Neo4j is a SQL database.", [1])
    w = World(
        answer((TEXT, [1]), claim), SUPPORTED, UNSUPPORTED, answer((TEXT, [1]), claim), SUPPORTED, UNSUPPORTED
    )

    outcome = w.agent.start(QUESTION, max_iterations=1)

    assert f"{TEXT} [[A#Intro]]" in outcome.note
    assert "## Removed claims\n\n- Neo4j is a SQL database. — unsupported" in outcome.note
    assert "confidence: degraded" in outcome.note
    assert len(w.retriever.queries) == 2


def test_req_05_no_claim_left_gives_insufficient_evidence():
    w = World(answer((TEXT, [1])), UNSUPPORTED)

    outcome = w.agent.start(QUESTION, max_iterations=0)

    assert "insufficient evidence" in outcome.note
    assert TEXT not in outcome.note.split("## Removed claims")[0]
    assert "confidence: degraded" in outcome.note


def test_req_05_empty_index_gives_insufficient_evidence_without_calling_the_model():
    w = World()
    w.vectors.chunks.clear()

    outcome = w.agent.start(QUESTION)

    assert "insufficient evidence" in outcome.note
    assert w.llm.calls == []


def test_req_52_degraded_completion_marks_the_note_and_names_the_step():
    mock = Completion(answer((TEXT, [1])), "mock", "mock-model", True, 10, 5)
    w = World(mock, SUPPORTED)

    outcome = w.agent.start(QUESTION)

    assert outcome.degraded_steps == ["draft"]
    assert "confidence: degraded" in outcome.note
    assert "- mock-model" in outcome.note


def test_req_54_approval_after_the_interrupt_repeats_no_model_call():
    w = World(answer((TEXT, [1])), SUPPORTED)
    thread_id = w.agent.start(QUESTION).thread_id
    calls_before = len(w.llm.calls)

    w.agent.resume(thread_id, approved=True)

    assert len(w.llm.calls) == calls_before == 2


def test_req_54_and_07_gateway_failure_propagates_and_resume_continues_from_the_checkpoint():
    w = World(answer((TEXT, [1])), GatewayDown("quota"), SUPPORTED)

    with pytest.raises(GatewayDown):
        w.agent.start(QUESTION, thread_id="t1")
    assert w.writer.notes == {}
    outcome = w.agent.resume("t1")

    assert outcome.status == "awaiting_approval"
    assert len(w.llm.calls) == 3  # the draft was not redone
    assert len(w.retriever.queries) == 1


def test_resume_of_an_unknown_thread_is_an_error():
    with pytest.raises(ValueError, match="unknown thread"):
        World().agent.resume("nope")


def test_req_50_merged_evidence_keeps_the_newest_items_first_within_twice_k():
    chunks = [chunk(f"c{n}", "N.md", f"S{n}", f"Section {n}.") for n in range(1, 25)]
    w = World(
        answer(("A", [1]), ("B", [1])),
        UNSUPPORTED,
        UNSUPPORTED,
        answer((TEXT, [1])),
        SUPPORTED,
        chunks=chunks,
    )
    ids = lambda lo, hi: [f"c{n}" for n in range(lo, hi)]  # noqa: E731
    w.retriever.script = {QUESTION: ids(1, 9), "A": ids(9, 17), "B": ids(17, 25)}

    w.agent.start(QUESTION, max_iterations=1)

    prompt = w.llm.calls[3]["messages"][1]["content"]  # the redraft sees 16 blocks, newest first
    assert prompt.index("#S9)") < prompt.index("#S17)")
    assert "[16] (N.md#S24)" in prompt
    assert "[17]" not in prompt
    assert "#S1)" not in prompt


@pytest.mark.parametrize(
    ("question", "name"),
    [
        ("¿Qué es Neo4j? ¡Explícame!", "2027-01-15 qué es neo4j explícame.md"),
        ("???", "2027-01-15 research.md"),
        ("a" * 90, f"2027-01-15 {'a' * 60}.md"),
    ],
)
def test_req_55_file_name_is_date_and_slug_of_the_question(question, name):
    w = World(answer((TEXT, [1])), SUPPORTED)

    outcome = w.agent.start(question)

    assert outcome.planned_path == f"Research/{name}"


def test_req_52_an_answer_the_gateway_could_not_structure_is_degraded_not_silently_insufficient():
    w = World(LLMOutputError("invalid_structured_output"))

    outcome = w.agent.start(QUESTION)

    assert outcome.degraded_steps == ["draft"]
    assert "confidence: degraded" in outcome.note and "insufficient evidence" in outcome.note


def test_req_52_a_claim_no_judge_could_check_is_removed_as_unverified_and_the_auditor_is_degraded():
    w = World(answer((TEXT, [1])), LLMOutputError("invalid_structured_output"))

    outcome = w.agent.start(QUESTION, max_iterations=0)

    assert f"- {TEXT} — unverified" in outcome.note
    assert "unsupported" not in outcome.note
    assert outcome.degraded_steps == ["fact_auditor"]
    assert "confidence: degraded" in outcome.note
