"""Data the indexer moves between the core and its ports (design §4–§5): plain, frozen and I/O-free."""
from dataclasses import dataclass

from researchcore.vault.chunker import Section


def vector_id(chunk_id: str, note_hash: str) -> str:
    """Id of a chunk's vector: it includes the note version, so a new version never overwrites the old one
    until the old one is purged (ADR-014). The graph and the vector store must agree on it."""
    return f"{chunk_id}@{note_hash[:12]}"


@dataclass(frozen=True)
class ResolvedLink:
    """One LINKS_TO / EMBEDS edge. `target` is a path for notes, folders and attachments, and the normalized
    link key for gaps (MissingNote). `target_key`/`target_name` are what the indexer matches to relink."""
    kind: str                           # "note" | "folder" | "attachment" | "missing" | "excluded"
    target: str
    target_key: str
    target_name: str
    alias: str | None = None
    heading: str | None = None
    embed: bool = False


@dataclass(frozen=True)
class NoteGraph:
    """Everything the structural layer stores for one note."""
    path: str
    title: str
    hash: str
    mtime: float
    frontmatter_error: bool
    folders: tuple[str, ...]            # ancestor folders, outermost first
    tags: tuple[str, ...]
    sections: tuple[Section, ...]
    links: tuple[ResolvedLink, ...]


@dataclass(frozen=True)
class EmbeddedChunk:
    id: str
    section_id: str
    note_path: str
    heading_path: str
    hash: str                           # hash of the note version that produced the chunk
    text: str
    vector: tuple[float, ...]


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    note_path: str
    heading_path: str
    text: str
    score: float


@dataclass(frozen=True)
class NoteInfo:
    """What the index stores about one note, apart from its text: enough to say the note is indexed."""
    path: str
    title: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class Gap:
    """An unresolved link target and how many links point at it."""
    target: str
    count: int
