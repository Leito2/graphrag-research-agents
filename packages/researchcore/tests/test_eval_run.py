import json

import pytest

from researchcore.answering import Answerer
from researchcore.eval.hidden_links import HiddenLink
from researchcore.eval.metrics import abstention_f1, citation_precision, cohen_kappa, recall_at_k
from researchcore.eval.questions import Question
from researchcore.eval.run import Judge, run_evaluation
from researchcore.eval.snapshot import build_manifest
from researchcore.indexing import EmbeddedChunk
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.ports import Completion
from researchcore.retrieval import VectorRetriever
from researchcore.testing import FakeEmbedder, FakeVectorStore, ScriptedLLM


def test_metric_definitions():
    assert (
        citation_precision(("A.md", "B.md"), ("A.md",)) == 0.5 and citation_precision((), ("A.md",)) is None
    )
    assert abstention_f1([(True, True), (True, False), (False, True), (False, False)]) == pytest.approx(0.5)
    assert abstention_f1([(False, False)]) == 0.0
    assert recall_at_k([(["X", "T"], "T"), (["X", "Y"], "T")], k=10) == 0.5
    assert recall_at_k([(["X", "T"], "T")], k=1) == 0.0
    assert cohen_kappa([True, False, True, False], [True, False, True, False]) == pytest.approx(1.0)
    assert cohen_kappa([True, True, False, False], [True, False, True, False]) == pytest.approx(0.0)


NOTES = {
    "Db/Neo4j.md": "Neo4j stores graphs.",
    "Db/Redis.md": "Redis stores keys.",
    "Ai/RAG.md": "RAG retrieves.",
}


def setup(answer_replies, judge_replies, judge_provider="ollama", judge_model="gemma3:4b"):
    vectors, embedder = FakeVectorStore(), FakeEmbedder()
    vectors.upsert(
        [
            EmbeddedChunk(f"{n}#H#0@h", f"{n}#H", n, "H", "h", t, tuple(embedder.embed_query(t)))
            for n, t in NOTES.items()
        ]
    )
    answers = ScriptedLLM(*answer_replies)
    judges = ScriptedLLM(*judge_replies, provider=judge_provider, model=judge_model)
    policy = CloudPolicy(consent=True)
    return (
        VectorRetriever(vectors, embedder, k=2),
        Answerer(VaultAwareLLM(answers, policy), "smart"),
        Judge(VaultAwareLLM(judges, policy), "judge"),
    )


QUESTIONS = [
    Question(
        "one_hop-001", "one_hop", "Neo4j stores graphs.", "Graphs.", ("Db/Neo4j.md",), "fast:groq:gpt-oss"
    ),
    Question(
        "unanswerable-001",
        "unanswerable",
        "Who won the 1930 cup?",
        "insufficient evidence",
        (),
        "fast:groq:gpt-oss",
    ),
]
CITE_FIRST = json.dumps(
    {"insufficient_evidence": False, "claims": [{"text": "It stores graphs.", "citations": [1]}]}
)
ABSTAIN = json.dumps({"insufficient_evidence": True, "claims": []})
CORRECT = json.dumps({"correct": True})


def run(retriever, answerer, judge, manifest=None, current=None, verdicts=None, hidden=()):
    manifest = manifest or build_manifest(NOTES, "20261125")
    return run_evaluation(
        run_id="r1",
        manifest=manifest,
        current=current or dict(manifest.notes),
        set_version="v0",
        questions=QUESTIONS,
        sample=["one_hop-001"],
        verdicts=verdicts or {"one_hop-001": "ok"},
        retriever=retriever,
        answerer=answerer,
        judge=judge,
        hidden_links=list(hidden),
    )


def test_req_35_report_per_type_and_mode():
    result, rows = run(
        *setup([CITE_FIRST, ABSTAIN], [CORRECT, CORRECT]),
        hidden=[HiddenLink("Ai/RAG.md", "Db/Neo4j.md", "Neo4j stores graphs.")],
    )
    assert result.valid and result.mode == "vector" and result.snapshot_id.startswith("20261125-")
    one_hop = result.per_type["one_hop"]
    assert (one_hop["questions"], one_hop["correctness"], one_hop["citation_precision"]) == (1, 1.0, 1.0)
    assert result.abstention_f1 == 1.0 and result.recall_at_10 == 1.0
    assert result.aliases == {"answer": "smart", "judge": "judge"} and result.set_version == "v0"
    assert "gemma-4-31b-it" in result.models["answer"] and result.tokens["prompt"] > 0
    assert {row["id"] for row in rows} == {"one_hop-001", "unanswerable-001"}  # answers stay outside


def test_req_36_degraded_judgment_invalidates_the_run():
    degraded = Completion(CORRECT, "mock", "mock-judge", True, 1, 1)
    result, _ = run(*setup([CITE_FIRST, ABSTAIN], [degraded, CORRECT]))
    assert not result.valid and "degraded" in result.invalid_reason


def test_a_run_refuses_unreviewed_sets_and_changed_snapshots():
    retriever, answerer, judge = setup([], [])
    with pytest.raises(Exception, match="no review"):
        run(retriever, answerer, judge, verdicts={"one_hop-001": ""})
    manifest = build_manifest(NOTES, "20261125")
    with pytest.raises(Exception, match="no longer matches"):
        run(retriever, answerer, judge, manifest=manifest, current={**manifest.notes, "New.md": "0" * 64})


def test_the_answerer_family_must_differ_from_the_generator_family():
    retriever, answerer, judge = setup([CITE_FIRST, ABSTAIN], [CORRECT, CORRECT])
    same = [
        Question(q.id, q.type, q.question, q.expected, q.sources, "fast:google:gemma-4-31b-it")
        for q in QUESTIONS
    ]
    manifest = build_manifest(NOTES, "d")
    result, _ = run_evaluation(
        run_id="r1",
        manifest=manifest,
        current=dict(manifest.notes),
        set_version="v0",
        questions=same,
        sample=[],
        verdicts={},
        retriever=retriever,
        answerer=answerer,
        judge=judge,
        hidden_links=[],
    )
    assert not result.valid and "family" in result.invalid_reason


def test_req_37_judge_agreement_reported():
    # the sampled question is judged twice: its answer, then its expected answer against the human verdict
    result, _ = run(*setup([CITE_FIRST, ABSTAIN], [CORRECT, CORRECT]))
    assert result.judge_agreement == {"pairs": 1, "agreement": 1.0, "kappa": None}


def test_calls_without_valid_structured_output_are_counted_and_invalidate_the_run():
    from researchcore.ports import LLMOutputError

    failure = LLMOutputError("no valid JSON")
    result, rows = run(*setup([failure, failure], [failure]))
    assert not result.valid and "structured output" in result.invalid_reason
    assert all(row["abstained"] for row in rows)  # failed answers count as no answer


def test_req_47_report_difference_to_b0_in_points():
    from researchcore.eval.metrics import compare

    b0 = {
        "one_hop": {"questions": 10, "correctness": 0.6, "citation_precision": 0.5, "abstained": 0.1},
        "global": {"questions": 3, "correctness": None, "citation_precision": None, "abstained": 0.0},
    }
    b2 = {
        "one_hop": {"questions": 10, "correctness": 0.72, "citation_precision": 0.45, "abstained": 0.1},
        "global": {"questions": 3, "correctness": 0.33, "citation_precision": None, "abstained": 0.0},
        "multi_hop": {"questions": 5, "correctness": 0.4, "citation_precision": 0.5, "abstained": 0.0},
    }
    diff = compare(b2, b0)
    assert diff["one_hop"] == {"correctness": 12.0, "citation_precision": -5.0, "abstained": 0.0}
    assert diff["global"] == {"correctness": None, "citation_precision": None, "abstained": 0.0}
    assert "multi_hop" not in diff  # no B0 number to compare with
