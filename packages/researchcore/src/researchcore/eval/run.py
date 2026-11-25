"""An evaluation run (REQ-35 – REQ-37): answer every kept question in one mode, judge, aggregate.

A run is refused on a changed snapshot or an unreviewed set, and it is marked invalid (its scores are not
results) when a degraded link answered or judged, or when the answerer shares a model family with the
question generator.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from statistics import mean
from typing import TYPE_CHECKING

from researchcore.eval.metrics import abstention_f1, citation_precision, cohen_kappa, recall_at_k
from researchcore.eval.questions import TARGET_MIX, apply_reviews, model_family, require_reviewed
from researchcore.eval.snapshot import require_unchanged
from researchcore.ports import LLMOutputError

if TYPE_CHECKING:
    from researchcore.answering import Answerer
    from researchcore.eval.hidden_links import HiddenLink
    from researchcore.eval.questions import Question
    from researchcore.eval.snapshot import Manifest
    from researchcore.llm import VaultAwareLLM
    from researchcore.retrieval import VectorRetriever

_VERDICT = {"type": "object", "required": ["correct"], "properties": {"correct": {"type": "boolean"}}}


@dataclass(frozen=True)
class Judgment:
    correct: bool
    degraded: bool
    model: str
    error: bool = False  # the judge produced no valid JSON


class Judge:
    def __init__(self, llm: VaultAwareLLM, alias: str):
        self.llm, self.alias = llm, alias

    def _ask(self, instruction: str, body: str) -> Judgment:
        try:
            done = self.llm.complete(
                self.alias,
                [
                    {"role": "system", "content": instruction + ' Reply with JSON {"correct": true|false}.'},
                    {"role": "user", "content": body},
                ],
                carries_vault_text=True,
                json_schema=_VERDICT,
                max_tokens=50,
            )
        except LLMOutputError:
            return Judgment(correct=False, degraded=False, model="", error=True)
        try:
            correct = bool(json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", done.text.strip()))["correct"])
        except (ValueError, KeyError, TypeError):
            correct = False
        return Judgment(correct, done.degraded, done.model)

    def judge(self, question: str, expected: str, answer: str) -> Judgment:
        return self._ask(
            "You grade an answer against a reference answer. It is correct if it states the same "
            "facts; extra correct detail is fine; any contradiction or omission of the key fact is "
            "incorrect.",
            f"Question: {question}\nReference: {expected}\nAnswer: {answer}",
        )

    def validate(self, question: str, expected: str, sources: str) -> Judgment:
        """Is the expected answer right and the question clear, given the source notes? (REQ-37)"""
        return self._ask(
            "You check an evaluation question. It is correct if the question is clear and the "
            "expected answer is right according to the sources.",
            f"Sources:\n<<<{sources}>>>\nQuestion: {question}\nExpected answer: {expected}",
        )


@dataclass
class RunResult:
    run_id: str
    snapshot_id: str
    set_version: str
    mode: str
    aliases: dict[str, str]
    models: dict[str, list[str]]
    questions: int
    per_type: dict[str, dict]
    abstention_f1: float
    recall_at_10: float | None
    judge_agreement: dict | None
    tokens: dict[str, int]
    valid: bool = True
    invalid_reason: str = ""
    degraded_calls: int = field(default=0)
    baseline: str | None = None  # the B0 run this one is compared with (REQ-47)
    vs_baseline: dict | None = None  # percentage points per question type


def run_evaluation(
    *,
    run_id: str,
    manifest: Manifest,
    current: dict[str, str],
    set_version: str,
    questions: list[Question],
    sample: list[str],
    verdicts: dict[str, str],
    retriever: VectorRetriever,
    answerer: Answerer,
    judge: Judge,
    hidden_links: list[HiddenLink],
    notes: dict[str, str] | None = None,
) -> tuple[RunResult, list[dict]]:
    """The aggregate result (safe for the repository) and one row per question (stays in EVAL_HOME)."""
    require_unchanged(manifest, current)  # REQ-26
    require_reviewed(sample, verdicts)  # REQ-30
    kept, _ = apply_reviews(questions, verdicts)  # REQ-31
    rows, judgments, answer_models, degraded, failed = [], [], set(), 0, 0
    for q in kept:
        answer = answerer.answer(q.question, retriever.retrieve(q.question))
        answer_models.add(answer.model) if answer.model else None
        degraded += answer.degraded
        failed += answer.error is not None
        # community evidence (global mode) resolves to its member notes for citation precision
        resolve = getattr(retriever, "cited_notes", None)
        cited = resolve(answer) if resolve else answer.cited_notes
        row = {
            "id": q.id,
            "type": q.type,
            "question": q.question,
            "answer": answer.text,
            "cited": list(cited),
            "abstained": answer.insufficient,
        }
        if q.type != "unanswerable":
            verdict = None if answer.insufficient else judge.judge(q.question, q.expected, answer.text)
            judgments += [verdict] if verdict else []
            row["correct"] = bool(verdict and verdict.correct)
            row["citation_precision"] = citation_precision(cited, q.sources)
        rows.append(row)

    per_type = {}
    for qtype in TARGET_MIX:
        typed = [r for r in rows if r["type"] == qtype]
        if typed:
            precisions = [r["citation_precision"] for r in typed if r.get("citation_precision") is not None]
            per_type[qtype] = {
                "questions": len(typed),
                "abstained": mean(r["abstained"] for r in typed),
                "correctness": None if qtype == "unanswerable" else mean(r["correct"] for r in typed),
                "citation_precision": mean(precisions) if precisions else None,
            }

    by_id = {q.id: q for q in questions}
    pairs = []  # REQ-37: judge vs human on the sample
    for qid in sample:
        q = by_id.get(qid)
        if q and q.type != "unanswerable":
            check = judge.validate(
                q.question, q.expected, "\n\n".join((notes or {}).get(s, "") for s in q.sources)
            )
            judgments.append(check)
            pairs.append((check.correct, verdicts[qid] == "ok"))
    agreement = (
        {
            "pairs": len(pairs),
            "agreement": mean(a == b for a, b in pairs),
            "kappa": cohen_kappa([a for a, _ in pairs], [b for _, b in pairs]),
        }
        if pairs
        else None
    )

    degraded += sum(j.degraded for j in judgments)
    failed += sum(j.error for j in judgments)
    records = answerer.llm.records + judge.llm.records
    generator_families = {model_family(q.generator.rsplit(":", 1)[-1]) for q in kept if q.generator}
    shared = generator_families & {model_family(m) for m in answer_models}
    result = RunResult(
        run_id=run_id,
        snapshot_id=manifest.snapshot_id,
        set_version=set_version,
        mode=retriever.name,
        aliases={"answer": answerer.alias, "judge": judge.alias},
        models={"answer": sorted(answer_models), "judge": sorted({j.model for j in judgments})},
        questions=len(kept),
        per_type=per_type,
        abstention_f1=abstention_f1([(r["abstained"], r["type"] == "unanswerable") for r in rows]),
        recall_at_10=recall_at_k(
            [(retriever.rank_notes(h.query, 10, exclude=h.source), h.target) for h in hidden_links], 10
        )
        if getattr(retriever, "supports_link_prediction", True)
        else None,
        judge_agreement=agreement,
        degraded_calls=degraded,
        tokens={
            "prompt": sum(r.prompt_tokens for r in records),
            "completion": sum(r.completion_tokens for r in records),
        },
    )
    if degraded:  # REQ-36
        result.valid, result.invalid_reason = (
            False,
            f"{degraded} answers or judgments came from degraded links",
        )
    elif failed:
        result.valid, result.invalid_reason = (
            False,
            f"{failed} answers or judgments had no valid structured output",
        )
    elif shared:  # REQ-29
        result.valid, result.invalid_reason = False, f"answer and generator share a model family ({shared})"
    return result, rows
