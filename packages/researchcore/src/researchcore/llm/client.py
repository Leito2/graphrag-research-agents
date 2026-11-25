"""The only way the core talks to a language model: exclusion, redaction and routing first, then a record."""
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from researchcore.llm.policy import CloudPolicy
from researchcore.llm.redact import redact
from researchcore.ports import LLM, Completion


class ExcludedContent(RuntimeError):
    """Text from an excluded folder or a private note was about to be sent (REQ-24)."""


@dataclass(frozen=True)
class CallRecord:
    """What a call cost and who answered (REQ-22). It never holds prompt or answer text."""
    alias: str
    provider: str
    model: str
    degraded: bool
    prompt_tokens: int
    completion_tokens: int
    redactions: dict[str, int] = field(default_factory=dict)


def _redact_messages(messages: list[dict]) -> tuple[list[dict], dict[str, int]]:
    totals: dict[str, int] = {}
    clean = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            content, counts = redact(content)
            for kind, n in counts.items():
                totals[kind] = totals.get(kind, 0) + n
        clean.append({**message, "content": content})
    return clean, totals


class VaultAwareLLM:
    def __init__(self, llm: LLM, policy: CloudPolicy,
                 is_excluded: Callable[[str], bool] = lambda path: False):
        self._llm, self._policy, self._is_excluded = llm, policy, is_excluded
        self.records: list[CallRecord] = []

    def complete(self, alias: str, messages: list[dict], *, carries_vault_text: bool,
                 sources: Iterable[str] = (), json_schema: dict | None = None,
                 max_tokens: int | None = None, untrusted: bool = False) -> Completion:
        """`sources` are the note paths whose text is in `messages`."""
        redactions: dict[str, int] = {}
        if carries_vault_text:
            if blocked := sorted(path for path in sources if self._is_excluded(path)):
                raise ExcludedContent(f"refusing to send text from excluded notes: {', '.join(blocked)}")
            messages, redactions = _redact_messages(messages)
        routed = self._policy.alias_for(alias, carries_vault_text)
        completion = self._llm.complete(routed, messages, json_schema=json_schema, max_tokens=max_tokens,
                                        untrusted=untrusted)
        self.records.append(CallRecord(routed, completion.provider, completion.model, completion.degraded,
                                       completion.prompt_tokens, completion.completion_tokens, redactions))
        return completion
