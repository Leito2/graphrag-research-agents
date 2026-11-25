"""The frozen copy of the vault that every evaluation runs on (PLAN §9, R9; REQ-25, REQ-26)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from researchcore.vault.parser import parse_note
from researchcore.vault.policy import IndexPolicy

if TYPE_CHECKING:
    from researchcore.ports import VaultReader


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Manifest:
    """Paths and content hashes only: this is the part of a snapshot that may live in the repository."""

    snapshot_id: str
    notes: dict[str, str] = field(compare=True)


def build_manifest(texts: dict[str, str], date: str) -> Manifest:
    notes = {path: text_hash(texts[path]) for path in sorted(texts)}
    digest = text_hash(json.dumps(notes, sort_keys=True))
    return Manifest(snapshot_id=f"{date}-{digest[:8]}", notes=notes)


def eligible_notes(vault: VaultReader, policy: IndexPolicy) -> dict[str, str]:
    """The notes an index would contain: same policy as indexing (REQ-16), so excluded text never enters."""
    notes = {}
    for path in vault.list_notes():
        text = vault.read(path)
        if policy.is_indexable(path, parse_note(text, path).tags):
            notes[path] = text
    return notes


@dataclass(frozen=True)
class SnapshotDiff:
    missing: list[str]
    changed: list[str]
    extra: list[str]


class SnapshotChanged(RuntimeError):
    def __init__(self, diff: SnapshotDiff):
        super().__init__(
            f"the snapshot no longer matches its manifest: {len(diff.missing)} missing, "
            f"{len(diff.changed)} changed, {len(diff.extra)} extra"
        )
        self.diff = diff


def require_unchanged(manifest: Manifest, current: dict[str, str]) -> None:
    """`current` is path -> hash, read from disk right now. Any difference stops the run (REQ-26)."""
    diff = SnapshotDiff(
        missing=sorted(set(manifest.notes) - set(current)),
        changed=sorted(p for p in set(manifest.notes) & set(current) if manifest.notes[p] != current[p]),
        extra=sorted(set(current) - set(manifest.notes)),
    )
    if diff.missing or diff.changed or diff.extra:
        raise SnapshotChanged(diff)
