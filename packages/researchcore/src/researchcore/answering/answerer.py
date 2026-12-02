"""Answer from evidence with cited claims, or "insufficient evidence" (REQ-05, REQ-08, REQ-33)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from researchcore.answering.prompt import SCHEMA, build_messages
from researchcore.ports import LLMOutputError, UntrustedContentBlocked

if TYPE_CHECKING:
    from researchcore.llm import VaultAwareLLM
    from researchcore.research.contracts import Evidence


@dataclass(frozen=True)
class Claim:
    text: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class Answer:
    claims: tuple[Claim, ...] = ()
    error: str | None = None  # "invalid_output" when the model's JSON was unusable
    model: str = ""
    degraded: bool = False

    @property
    def insufficient(self) -> bool:
        return not self.claims

    @property
    def text(self) -> str:
        return " ".join(c.text for c in self.claims) or "insufficient evidence"

    @property
    def cited_notes(self) -> tuple[str, ...]:
        notes = [e.locator.split("#", 1)[0] for c in self.claims for e in c.evidence]
        return tuple(dict.fromkeys(notes))


class Answerer:
    def __init__(
        self,
        llm: VaultAwareLLM,
        alias: str,
        build: Callable[[str, list[Evidence]], list[dict]] = build_messages,
    ):
        """`build` is the prompt builder: `deep-research` brings its own, which labels web blocks."""
        self.llm, self.alias, self._build = llm, alias, build

    def answer(self, question: str, evidence: list[Evidence]) -> Answer:
        if not evidence:
            return Answer()
        try:
            done = self.llm.complete(
                self.alias,
                self._build(question, evidence),
                carries_vault_text=any(e.source == "vault" for e in evidence),
                sources=[  # vault notes only: a web URL is not a note path
                    e.locator.split("#", 1)[0]
                    for e in evidence
                    if e.source == "vault" and not e.locator.startswith("community:")
                ],
                json_schema=SCHEMA,
                untrusted=any(e.untrusted for e in evidence),
            )
        except (LLMOutputError, UntrustedContentBlocked):  # no valid JSON after repair, or blocked
            return Answer(error="invalid_output")
        try:
            data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", done.text.strip()))
            # A cited claim stands even if the flag is also set (small models raise both); the flag alone,
            # with no cited claim, is an abstention.
            raw_claims = list(data.get("claims") or [])
        except (ValueError, AttributeError):
            return Answer(error="invalid_output", model=done.model, degraded=done.degraded)
        claims = []
        for raw in raw_claims:
            cited = tuple(
                evidence[n - 1]
                for n in raw.get("citations") or []
                if isinstance(n, int) and 1 <= n <= len(evidence)
            )
            if cited and str(raw.get("text", "")).strip():  # an uncited claim is dropped (REQ-08)
                claims.append(Claim(str(raw["text"]).strip(), cited))
        return Answer(tuple(claims), model=done.model, degraded=done.degraded)
