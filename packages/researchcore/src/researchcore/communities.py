"""Communities of notes for the global mode (REQ-42, REQ-43, ADR-023): the model and the hashing rules.

A community's `members_hash` covers its members and their content. A stored summary is valid only while it was
written for the current `members_hash`; the index `fingerprint` covers every indexed note.
"""

import hashlib
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Community:
    id: str
    members: tuple[str, ...]  # note paths, sorted
    members_hash: str
    summary: str | None = None
    summary_hash: str | None = None  # the members_hash the summary was written for
    vector: tuple[float, ...] | None = None  # the summary's embedding, for global pre-selection

    @property
    def summary_is_current(self) -> bool:
        return self.summary is not None and self.summary_hash == self.members_hash


def members_hash(note_hashes: dict[str, str]) -> str:
    """note path -> note content hash, for the members of one community."""
    return hashlib.sha256(json.dumps(sorted(note_hashes.items())).encode("utf-8")).hexdigest()


def fingerprint(note_hashes: dict[str, str]) -> str:
    """The same rule over every indexed note: it changes whenever any note is added, removed or edited."""
    return members_hash(note_hashes)
