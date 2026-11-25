"""What happens to the vault (events in) and what the indexer did about it (report out)."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class VaultEvent:
    """A change in the vault. `old_path` is set only for "moved" events."""
    kind: str                           # "created" | "modified" | "deleted" | "moved"
    path: str
    old_path: str | None = None


@dataclass
class IndexReport:
    """Counters and problems of one indexing run; it contains paths, never note content (REQ-20)."""
    indexed: int = 0                    # notes parsed, embedded and written
    unchanged: int = 0                  # notes whose hash matched the committed one (REQ-19)
    removed: int = 0                    # notes deleted from both stores
    relinked: int = 0                   # notes whose links were rewritten without re-embedding
    unreadable: list[str] = field(default_factory=list)
    frontmatter_errors: list[str] = field(default_factory=list)
