"""The research graph (design §5, ADR-026, ADR-027, ADR-031): LangGraph over the core steps of `ask` and
`deep-research`, with a human approval gate.

Nodes are thin: each calls one core step and returns the state update. Every transition goes through the
deterministic `leader.next_step`, and the checkpointer saves the state after each node, so a resumed thread
never repeats a completed step.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel

from researchcore.research import contracts
from researchcore.research.contracts import ResearchNote, ResearchState
from researchcore.research.leader import next_step
from researchcore.research.note import date_of, filename, render

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

    from researchcore.ports import NoteWriter
    from researchcore.research.ask import AskSteps
    from researchcore.research.contracts import Mode
    from researchcore.research.deep import DeepSteps

_ROUTES = [
    "vault_analyst",
    "planner",
    "web_researcher",
    "draft",
    "fact_auditor",
    "targeted",
    "finalize",
    "human",
    "writer",
]
_MODES = ("ask", "deep-research")


def checkpoint_serde() -> JsonPlusSerializer:
    """Checkpoints load LangGraph's safe types plus the research contracts, and nothing else (strict msgpack).

    Without the list, LangGraph warns on every load and will block these types in a future version."""
    models = [
        kind
        for kind in vars(contracts).values()
        if isinstance(kind, type) and issubclass(kind, BaseModel) and kind.__module__ == contracts.__name__
    ]
    return JsonPlusSerializer(allowed_msgpack_modules=models)


@dataclass(frozen=True)
class Outcome:
    """Where a thread stands after `start` or `resume`."""

    thread_id: str
    status: Literal["awaiting_approval", "written", "rejected"]
    note: str  # the rendered Markdown, as it is or would be written
    planned_path: str  # vault-relative path the writer will try first
    written_path: str | None = None  # set once the note is on disk
    degraded_steps: list[str] = field(default_factory=list)
    degraded_providers: list[str] = field(default_factory=list)  # deep-research: search providers that failed


class ResearchAgent:
    def __init__(
        self,
        steps: AskSteps,
        writer: NoteWriter,
        checkpointer: BaseCheckpointSaver,
        output_dir: str,
        deep: DeepSteps | None = None,
    ):
        """`steps` serve `ask`; `deep` serves `deep-research`, which fails to start without it."""
        self._steps, self._deep, self._writer, self._output_dir = steps, deep, writer, output_dir
        self._checkpointer = checkpointer
        self._written: dict[str, str] = {}
        self._graph = self._build(checkpointer)

    def start(
        self,
        question: str,
        mode: Mode = "ask",
        retrieval_mode: str = "local",
        max_iterations: int = 2,
        thread_id: str | None = None,
    ) -> Outcome:
        """Run a new thread until it needs approval. Exceptions propagate; the thread stays resumable."""
        if mode not in _MODES:
            raise ValueError(f"unknown mode {mode!r}: expected one of {', '.join(_MODES)}")
        if mode == "deep-research" and self._deep is None:
            raise ValueError("deep-research needs the web steps (DeepSteps), and this agent has none")
        thread_id = thread_id or uuid.uuid4().hex
        state = ResearchState(
            question=question,
            mode=mode,
            thread_id=thread_id,
            retrieval_mode=retrieval_mode,
            max_iterations=max_iterations,
        )
        self._graph.invoke(state, _config(thread_id))
        return self._outcome(thread_id)

    def resume(self, thread_id: str, approved: bool | None = None) -> Outcome:
        """Continue a thread: with a decision at the approval gate, with `None` from the last checkpoint."""
        self._snapshot(thread_id)
        resume = None if approved is None else Command(resume={"approved": approved})
        self._graph.invoke(resume, _config(thread_id))
        return self._outcome(thread_id)

    def awaiting(self, thread_id: str) -> Outcome | None:
        """The pending approval of a thread, or `None` if it is mid-run or finished."""
        return self._outcome(thread_id) if self._snapshot(thread_id).interrupts else None

    def retrieval_mode(self, thread_id: str) -> str:
        return self._snapshot(thread_id).values["retrieval_mode"]

    def mode(self, thread_id: str) -> str:
        return self._snapshot(thread_id).values["mode"]

    def pending(self) -> list[tuple[str, str]]:
        """(thread id, question) of every thread waiting for approval, from the checkpointer."""
        ids = dict.fromkeys(c.config["configurable"]["thread_id"] for c in self._checkpointer.list(None))
        snapshots = {thread_id: self._snapshot(thread_id) for thread_id in ids}
        return [(i, s.values["question"]) for i, s in snapshots.items() if s.interrupts]

    def _snapshot(self, thread_id: str):
        snapshot = self._graph.get_state(_config(thread_id))
        if not snapshot.values:
            raise ValueError(f"unknown thread {thread_id!r}")
        return snapshot

    def _build(self, checkpointer: BaseCheckpointSaver):
        graph = StateGraph(ResearchState)
        graph.add_node("vault_analyst", self._steps.analyst)
        graph.add_node("planner", lambda state: self._web_steps().planner(state))
        graph.add_node("web_researcher", lambda state: self._web_steps().web(state))
        graph.add_node("draft", lambda state: self._steps_of(state).draft(state))
        graph.add_node("fact_auditor", lambda state: self._steps_of(state).audit(state))
        graph.add_node("targeted", lambda state: self._web_steps().targeted(state))
        graph.add_node("finalize", lambda state: self._steps_of(state).finalize(state))
        graph.add_node("human", self._human)
        graph.add_node("writer", self._write)
        targets = {**{name: name for name in _ROUTES}, "end": END}
        graph.add_conditional_edges(START, next_step, targets)
        for name in _ROUTES:
            graph.add_conditional_edges(name, next_step, targets)
        return graph.compile(checkpointer=checkpointer)

    def _web_steps(self) -> DeepSteps:
        if self._deep is None:
            raise ValueError("deep-research needs the web steps (DeepSteps), and this agent has none")
        return self._deep

    def _steps_of(self, state: ResearchState) -> AskSteps | DeepSteps:
        """The steps that serve the thread's mode: both have `draft`, `audit` and `finalize`."""
        return self._web_steps() if state.mode == "deep-research" else self._steps

    def _planned(self, state: ResearchState) -> str:
        return f"{self._output_dir}/{filename(_note(state), date_of(state))}"

    def _human(self, state: ResearchState) -> dict:
        """Pause for the decision. The node re-runs from its start on resume, so it does no work before."""
        decision = interrupt(
            {
                "note": render(_note(state), state),
                "path": self._planned(state),
                "degraded_steps": state.degraded_steps,
                "degraded_providers": state.degraded_providers,
            }
        )
        approved = bool(decision["approved"])
        return {"approved": approved, **({} if approved else {"status": "done"})}

    def _write(self, state: ResearchState) -> dict:
        note = _note(state)
        name = filename(note, date_of(state))
        self._written[state.thread_id] = self._writer.write(name, render(note, state))
        return {"status": "done"}

    def _outcome(self, thread_id: str) -> Outcome:
        snapshot = self._graph.get_state(_config(thread_id))
        state = ResearchState.model_validate(snapshot.values)
        if snapshot.interrupts:
            payload = snapshot.interrupts[0].value
            return Outcome(
                thread_id,
                "awaiting_approval",
                payload["note"],
                payload["path"],
                None,
                payload["degraded_steps"],
                payload.get("degraded_providers", []),
            )
        status = "written" if state.approved else "rejected"
        return Outcome(
            thread_id,
            status,
            render(_note(state), state),
            self._planned(state),
            self._written.get(thread_id),
            state.degraded_steps,
            state.degraded_providers,
        )


def _note(state: ResearchState) -> ResearchNote:
    if state.note is None:
        raise ValueError(f"thread {state.thread_id!r} has no drafted note (status {state.status!r})")
    return state.note


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}
