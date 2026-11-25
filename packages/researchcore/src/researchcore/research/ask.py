"""The steps of the `ask` agent (design §3, ADR-026): pure functions of the state, no framework.

Each step takes the `ResearchState` and returns the update to merge into it. The `status` says which step
finished, which is all `leader.next_step` reads to route.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol

from researchcore.answering import DEFAULT_K, Claim
from researchcore.research.contracts import Citation, RemovedClaim, ResearchNote

if TYPE_CHECKING:
    from researchcore.answering import Answerer
    from researchcore.llm import VaultAwareLLM
    from researchcore.ports import Clock
    from researchcore.research.audit import FactAuditor
    from researchcore.research.contracts import Evidence, ResearchState


class Retriever(Protocol):
    """A retrieval mode: `VectorRetriever`, `LocalRetriever` or `GlobalRetriever`."""

    name: str

    def retrieve(self, question: str) -> list[Evidence]: ...


class AskSteps:
    def __init__(
        self,
        retriever: Retriever,
        answerer: Answerer,
        auditor: FactAuditor,
        clock: Clock,
        k: int = DEFAULT_K,
        llm: VaultAwareLLM | None = None,
    ):
        """`llm` is the gateway the answerer and the auditor share: its call records name the models used."""
        self._retriever, self._answerer, self._auditor, self._clock = retriever, answerer, auditor, clock
        self.k, self._llm = k, llm

    def analyst(self, state: ResearchState) -> dict:
        """First pass: retrieve the question. Later passes: one retrieval per flagged claim (REQ-50)."""
        flagged = _flagged_claims(state)
        if not flagged:
            created = state.created_at or datetime.fromtimestamp(self._clock.now(), UTC).isoformat()
            evidence = self._retriever.retrieve(state.question)
            status = "analyzed" if state.mode == "deep-research" else "researching"
            return {"evidence": evidence[: 2 * self.k], "status": status, "created_at": created}
        fresh = [e for text in flagged for e in self._retriever.retrieve(text)]
        unique: dict[str, Evidence] = {}
        for e in [*fresh, *state.evidence]:  # the newest copy of an id wins and the newest items come first
            unique.setdefault(e.id, e)
        evidence = list(unique.values())[: 2 * self.k]
        return {"evidence": evidence, "iteration": state.iteration + 1, "status": "researching"}

    def draft(self, state: ResearchState) -> dict:
        return self.draft_with(state, self._answerer)

    def draft_with(self, state: ResearchState, answerer: Answerer) -> dict:
        """The draft step with another answerer: `deep-research` brings its own prompt."""
        start = mark_calls(self._llm)
        answer = answerer.answer(state.question, state.evidence)
        note = ResearchNote(
            title=state.question[:80],
            mode=state.mode,
            question=state.question,
            body="\n\n".join(c.text for c in answer.claims) or None,  # None: insufficient evidence (REQ-05)
            citations=[
                Citation(claim=c.text, evidence_ids=[e.id for e in c.evidence]) for c in answer.claims
            ],
            confidence="high",
        )
        seen = seen_calls(self._llm, state, "draft", start)
        if answer.error and "draft" not in seen["degraded_steps"]:  # unusable output, not "no evidence"
            seen["degraded_steps"].append("draft")
        return {"note": note, "findings": [], "status": "synthesizing", **seen}

    def audit(self, state: ResearchState) -> dict:
        start = mark_calls(self._llm)
        note = _note(state)
        findings = self._auditor.audit(claims_of(state))
        seen = seen_calls(self._llm, state, "fact_auditor", start)
        if any(f.kind == "unverified" for f in findings) and "fact_auditor" not in seen["degraded_steps"]:
            seen["degraded_steps"].append("fact_auditor")  # no judge checked these claims (REQ-52)
        return {
            "findings": findings,
            "note": note.model_copy(update={"findings": findings}),
            "status": "auditing",
            **seen,
        }

    def finalize(self, state: ResearchState) -> dict:
        """Drop the claims that still have an open high finding and say why (REQ-51, REQ-52)."""
        note = _note(state)
        reasons = removals(state)
        kept = [c for i, c in enumerate(note.citations) if i not in reasons]
        removed = [
            RemovedClaim(claim=note.citations[i].claim, reason=reason)
            for i, reason in sorted(reasons.items())
        ]
        note = note.model_copy(
            update={
                "citations": kept,
                "body": "\n\n".join(c.claim for c in kept) or None,
                "removed_claims": removed,
                "confidence": "degraded" if removed or state.degraded_steps else "high",
            }
        )
        return {"note": note, "status": "awaiting_human"}


def _note(state: ResearchState) -> ResearchNote:
    if state.note is None:
        raise ValueError(f"step needs a drafted note, status is {state.status!r}")
    return state.note


def _flagged_claims(state: ResearchState) -> list[str]:
    """Texts of the claims with an open high finding: the targets of a re-retrieval."""
    if state.note is None:
        return []
    indexes = sorted(
        {
            f.claim_index
            for f in state.findings
            if f.severity == "high" and not f.resolved and f.claim_index is not None
        }
    )
    return [state.note.citations[i].claim for i in indexes if i < len(state.note.citations)]


def mark_calls(llm: VaultAwareLLM | None) -> int:
    """Where a step starts in the gateway's call records."""
    return len(llm.records) if llm else 0


def seen_calls(llm: VaultAwareLLM | None, state: ResearchState, step: str, start: int) -> dict:
    """Models that answered and, when one was degraded, the step's name (REQ-22, REQ-52)."""
    records = llm.records[start:] if llm else []
    models = list(dict.fromkeys([*state.models, *(r.model for r in records)]))
    degraded = [*state.degraded_steps]
    if any(r.degraded for r in records) and step not in degraded:
        degraded.append(step)
    return {"models": models, "degraded_steps": degraded}


def claims_of(state: ResearchState) -> list[Claim]:
    """The draft's claims with the evidence each one cites."""
    by_id = {e.id: e for e in state.evidence}
    return [Claim(c.claim, tuple(by_id[i] for i in c.evidence_ids)) for c in _note(state).citations]


def removals(state: ResearchState) -> dict[int, str]:
    """Claim index -> why it goes: the claims with an open high finding (REQ-51)."""
    return {
        f.claim_index: f.kind if f.kind in ("stale", "unverified") else "unsupported"
        for f in state.findings
        if f.severity == "high" and not f.resolved and f.claim_index is not None
    }
