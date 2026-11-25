"""What happens to the vault (events in) and what the indexer did about it (report out)."""
from dataclasses import dataclass, field

from researchcore.indexing.model import Gap


@dataclass(frozen=True)
class VaultEvent:
    """A change in the vault. `old_path` is set only for "moved" events."""
    kind: str                           # "created" | "modified" | "deleted" | "moved"
    path: str
    old_path: str | None = None


@dataclass(frozen=True)
class Freshness:
    """How long a change took to become retrievable (REQ-20): paths and times only, never content."""
    path: str
    mtime: float
    committed_at: float
    seconds: float


@dataclass
class IndexReport:
    """Counters and problems of one indexing run; it contains paths, never note content (REQ-20)."""
    indexed: int = 0                    # notes parsed, embedded and written
    unchanged: int = 0                  # notes whose hash matched the committed one (REQ-19)
    removed: int = 0                    # notes deleted from both stores
    relinked: int = 0                   # notes whose links were rewritten without re-embedding
    unreadable: list[str] = field(default_factory=list)
    frontmatter_errors: list[str] = field(default_factory=list)
    freshness: list[Freshness] = field(default_factory=list)   # one per note committed by a live event


@dataclass(frozen=True)
class VaultReport:
    """Health of the index (design 6.5): what the user needs to fix or review in the vault."""
    notes: int
    gaps: list[Gap]
    orphans: list[str]
    frontmatter_errors: list[str]
    unreadable: list[str]
    freshness_p50: float | None
    freshness_p95: float | None
