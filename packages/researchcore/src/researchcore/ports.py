"""Ports (ADR-012): the interfaces the core needs from the outside world. Adapters live in `researchadapters`.

A port is added by the milestone that first needs it, not speculatively: GraphStore, VectorStore, Embedder and
Clock (M1), LLM (M2), NoteWriter (M5), WebSearch, PageFetcher and ScholarSearch (M6), Sandbox (M7).
"""
from dataclasses import dataclass
from typing import Protocol

from researchcore.communities import Community
from researchcore.eval.snapshot import Manifest
from researchcore.indexing.model import EmbeddedChunk, Gap, Hit, NoteGraph, NoteInfo, ResolvedLink


class VaultReader(Protocol):
    """Read-only access to the Obsidian vault (ADR-003)."""

    def list_notes(self) -> list[str]:
        """Vault-relative POSIX paths of every indexed note."""
        ...

    def list_attachments(self) -> list[str]:
        """Vault-relative POSIX paths of every non-note file: the targets of embeds."""
        ...

    def read(self, rel_path: str) -> str: ...

    def mtime(self, rel_path: str) -> float:
        """Modification time of a note, in seconds since the epoch (freshness measurement, REQ-20)."""
        ...


class GraphStore(Protocol):
    """The structural graph (PLAN §4.1). `Note.hash` is the commit marker of a note (ADR-014)."""

    def ensure_schema(self) -> None: ...

    def note_hashes(self) -> dict[str, str]:
        """Path -> content hash of every committed note."""
        ...

    def previous_paths(self) -> dict[str, str]:
        """Old link key -> current path, for notes that were renamed or moved."""
        ...

    def upsert_note(self, graph: NoteGraph) -> None:
        """Replace one note's subgraph in a single transaction; the hash is written last."""
        ...

    def relink(self, path: str, links: list[ResolvedLink]) -> None:
        """Rewrite only the links of a note, without touching sections or chunks (REQ-19)."""
        ...

    def delete_note(self, path: str) -> None:
        """Remove the note, and forget the previous paths that pointed at it."""
        ...

    def record_move(self, old: str, new: str) -> None: ...

    def sources_linking(self, keys: set[str], names: set[str]) -> set[str]:
        """Paths of the notes with a link whose target_key is in `keys` or whose target_name is in `names`."""
        ...

    def gaps(self) -> list[Gap]:
        """Unresolved link targets with their number of incoming links, most linked first."""
        ...

    def orphans(self) -> list[str]:
        """Notes with no incoming LINKS_TO or EMBEDS from another note."""
        ...


class VectorStore(Protocol):
    def ensure_collection(self, dim: int) -> None: ...

    def upsert(self, chunks: list[EmbeddedChunk]) -> None: ...

    def delete_note(self, path: str, except_hash: str | None = None) -> None:
        """Remove the note's chunks, keeping those whose hash equals `except_hash`."""
        ...

    def search(self, vector: list[float], k: int) -> list[Hit]: ...


class Embedder(Protocol):
    dim: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


@dataclass(frozen=True)
class Completion:
    """One answer from the LLM gateway, with who really produced it (REQ-22)."""
    text: str
    provider: str                       # "google", "groq", "ollama", "mock"...
    model: str
    degraded: bool                      # a low-quality last resort answered: the mock or a degraded link
    prompt_tokens: int
    completion_tokens: int
    flags: tuple[str, ...] = ()         # guardrail findings the gateway reported (REQ-09)


class LLMOutputError(RuntimeError):
    """The model produced no output matching the requested JSON schema (the gateway's repair also failed)."""


class UntrustedContentBlocked(RuntimeError):
    """The gateway refused a request because its untrusted content looks like a prompt injection (REQ-61)."""


class LLMRequestRejected(RuntimeError):
    """The gateway refused a request outright (4xx other than a blocked prompt); `status` is its HTTP code.

    401 and 403 mean the credentials or the alias are wrong: no later call will do better.
    """

    def __init__(self, status: int, message: str = ""):
        super().__init__(message or f"request rejected ({status})")
        self.status = status


class LLM(Protocol):
    """Every language-model call goes through the llm-gateway (ADR-008), by alias, never by model."""

    def complete(self, alias: str, messages: list[dict], *, json_schema: dict | None = None,
                 max_tokens: int | None = None, untrusted: bool = False) -> Completion: ...


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    snippet: str


@dataclass(frozen=True)
class SearchResults:
    results: list[SearchResult]
    unresponsive: list[str]             # SearXNG engines that failed to answer this query (REQ-06)


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str


class SearchUnavailable(RuntimeError):
    """The search provider failed, was blocked or rate-limited (REQ-62)."""


class NotExtractable(RuntimeError):
    """A page could not be fetched or its text extracted; the message is the reason (REQ-61)."""


class WebSearch(Protocol):
    def search(self, query: str) -> SearchResults:
        """Results for one query. The adapter keeps at least 1 s between two queries and applies a 10 s
        timeout. Raises `SearchUnavailable`."""
        ...


class PageFetcher(Protocol):
    def fetch(self, url: str) -> Page:
        """The readable text of one page. The adapter applies the 10 s timeout and `robots.txt`. Raises
        `NotExtractable` with the reason."""
        ...


class StoreUnavailable(RuntimeError):
    """A backing service (`neo4j`, `embedder`) cannot answer; `service` names it (REQ-73)."""

    def __init__(self, service: str, message: str = ""):
        super().__init__(message or f"{service} is unavailable")
        self.service = service


class GraphQuery(Protocol):
    """Read-only questions to the structural graph (REQ-40, REQ-46). Every result is bounded."""

    def neighbors(self, notes: list[str], per_note: int, via_tags: bool = False) -> dict[str, list[str]]:
        """Indexed notes one LINKS_TO hop away (either direction), fewest incoming links first; with
        `via_tags`, notes sharing a tag fill the rest of the cap."""
        ...

    def chunks(self, notes: list[str]) -> list[EmbeddedChunk]:
        """The stored chunks of these notes, with their vectors."""
        ...

    def backlinks(self, note: str, limit: int) -> list[str]: ...

    def shortest_path(self, source: str, target: str, max_hops: int) -> list[str]:
        """Note paths from source to target over note-to-note links, or [] when none within max_hops."""
        ...

    def orphans(self, limit: int) -> list[str]: ...

    def unresolved(self, limit: int) -> list[Gap]: ...

    def central(self, limit: int) -> list[tuple[str, float]]:
        """Notes by PageRank over note-to-note links, highest first."""
        ...

    def notes_by_tag(self, tag: str, limit: int) -> list[str]:
        """Paths of the notes tagged `tag` or a nested `tag/...`, ordered by path (REQ-68)."""
        ...

    def note_infos(self, paths: list[str]) -> dict[str, NoteInfo]:
        """The indexed notes among `paths`; a path that is not in the index is absent from the result."""
        ...


class CommunityStore(Protocol):
    """Communities of notes over note-to-note links, with their summaries (REQ-42, REQ-43, ADR-023)."""

    def compute(self, seed: int = 42) -> str:
        """Recompute the communities (seeded); return the index fingerprint they were computed on.
        Summaries carry over only to communities whose members and contents are unchanged."""
        ...

    def communities(self) -> list[Community]: ...

    def save_summary(
        self, community_id: str, summary: str, members_hash: str, vector: list[float]
    ) -> None: ...

    def fingerprint(self) -> str:
        """The fingerprint of the index as it is now."""
        ...

    def computed_fingerprint(self) -> str | None:
        """The fingerprint the stored communities were computed on, or None if never computed."""
        ...


class Snapshotter(Protocol):
    """Frozen copies of the vault for evaluation, kept outside the repository and the vault (REQ-25)."""

    def create(self, notes: dict[str, str], date: str) -> Manifest: ...

    def load_manifest(self, snapshot_id: str) -> Manifest: ...

    def current(self, snapshot_id: str) -> dict[str, str]:
        """Path -> content hash of the snapshot as it is on disk now (REQ-26)."""
        ...


class NoteWriter(Protocol):
    """The only write path into the vault: new files inside the research output folder (REQ-12)."""

    def write(self, name: str, text: str) -> str:
        """Save `text` as a new note called `name` and return the vault-relative POSIX path written. Never
        overwrites: a taken name gets a numeric suffix (`... (2).md`)."""
        ...


class Clock(Protocol):
    def now(self) -> float:
        """Seconds since the epoch."""
        ...
