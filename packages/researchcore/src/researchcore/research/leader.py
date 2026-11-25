"""Deterministic Leader (inherited ADR-HARNESS-001, PLAN ADR-2): transitions read the state, never an LLM."""
from typing import Literal

from researchcore.research.contracts import ResearchState

Next = Literal[
    "planner", "fact_auditor", "synthesis", "human", "writer", "end", "vault_analyst", "draft", "finalize"
]


def next_step(state: ResearchState) -> Next:
    if state.mode == "ask":
        return _ask_step(state)
    if state.status == "planning":
        return "planner"
    if state.status == "researching":
        return "fact_auditor"
    if state.status == "auditing":
        open_high = [f for f in state.findings if f.severity == "high" and not f.resolved]
        if open_high and state.iteration < state.max_iterations:
            return "planner"               # re-investigate (bounded loop)
        return "synthesis"                 # converged, or bound reached => degraded confidence
    if state.status == "synthesizing" and state.note is not None:
        return "human"                     # nothing is written to the vault without approval (ADR-11)
    if state.status == "awaiting_human" and state.approved is not None:
        return "writer" if state.approved else "end"
    return "end"


def _ask_step(state: ResearchState) -> Next:
    """`ask` routing (design §2, ADR-026): the status says which step finished last."""
    if state.status == "planning":
        return "vault_analyst"
    if state.status == "researching":
        return "draft"
    if state.status == "synthesizing":
        return "fact_auditor"
    if state.status == "auditing":
        open_high = [f for f in state.findings if f.severity == "high" and not f.resolved]
        if open_high and state.iteration < state.max_iterations:
            return "vault_analyst"         # targeted re-retrieval (REQ-50)
        return "finalize"
    if state.status == "awaiting_human":
        if state.approved is None:
            return "human"
        return "writer" if state.approved else "end"
    return "end"
