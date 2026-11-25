"""Deterministic Leader (inherited ADR-HARNESS-001, PLAN ADR-2): transitions read the state, never an LLM."""
from typing import Literal

from researchcore.research.contracts import ResearchState

Next = Literal[
    "planner", "fact_auditor", "human", "writer", "end", "vault_analyst", "draft", "finalize",
    "web_researcher", "targeted",
]


def next_step(state: ResearchState) -> Next:
    if state.mode == "ask":
        return _ask_step(state)
    if state.mode == "deep-research":
        return _deep_step(state)
    return "end"                           # staleness-audit, gap-map, study-plan: no nodes yet


def _deep_step(state: ResearchState) -> Next:
    """`deep-research` routing (deep-research design §2, ADR-031): the status says which step ran last."""
    if state.status == "planning":
        return "vault_analyst"
    if state.status == "analyzed":
        return "planner"
    if state.status == "planned":
        return "web_researcher"
    if state.status == "researching":
        return "draft"
    if state.status == "synthesizing":
        return "fact_auditor"
    if state.status == "auditing":
        open_high = [f for f in state.findings if f.severity == "high" and not f.resolved]
        if open_high and state.iteration < state.max_iterations:
            return "targeted"              # targeted web and vault round (REQ-65, bounded loop)
        return "finalize"
    if state.status == "awaiting_human":
        if state.approved is None:
            return "human"                 # nothing is written to the vault without approval (ADR-11)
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
