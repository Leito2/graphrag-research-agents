"""What a tool result may carry (REQ-71, REQ-72): one object, so every result passes the same two rules."""

from __future__ import annotations

from typing import TYPE_CHECKING

from researchcore.tools.errors import ToolInputError, services

if TYPE_CHECKING:
    from researchcore.indexing.model import NoteInfo
    from researchcore.ports import GraphQuery
    from researchcore.vault.policy import IndexPolicy


class Disclosure:
    def __init__(self, policy: IndexPolicy, consent: bool, query: GraphQuery):
        self._policy, self._consent, self._query = policy, consent, query

    @property
    def allows_text(self) -> bool:
        """Note text, and what a model wrote from it, may leave only with `VAULT_CLOUD_CONSENT` (REQ-71)."""
        return self._consent

    def visible_infos(self, paths: list[str]) -> dict[str, NoteInfo]:
        """The notes among `paths` that are indexable under the policy and in the index (REQ-72)."""
        with services():
            infos = self._query.note_infos(list(dict.fromkeys(paths)))
        return {p: i for p, i in infos.items() if self._policy.is_indexable(p, i.tags)}

    def visible(self, path: str) -> bool:
        return path in self.visible_infos([path])

    def only_visible(self, paths: list[str]) -> list[str]:
        """`paths` without the hidden ones, order kept."""
        shown = self.visible_infos(paths)
        return [p for p in paths if p in shown]

    def require(self, path: str, arg: str = "path") -> NoteInfo:
        """The note, or the one error a hidden note and a missing note share (REQ-72)."""
        info = self.visible_infos([path]).get(path)
        if info is None:
            raise ToolInputError(arg, "no such note")
        return info
