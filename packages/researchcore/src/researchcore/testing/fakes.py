"""In-memory implementations of the ports, with the same observable behavior as the real adapters."""
import hashlib
import math
from dataclasses import replace

from researchcore.indexing.model import EmbeddedChunk, Gap, Hit, NoteGraph, ResolvedLink
from researchcore.ports import Completion
from researchcore.vault.resolver import note_key


class FakeVault:
    def __init__(self, files: dict[str, str] | None = None, attachments: list[str] | None = None):
        self.files = dict(files or {})
        self.attachments = list(attachments or [])
        self.mtimes = dict.fromkeys(self.files, 0.0)
        self.unreadable: set[str] = set()

    def write(self, path: str, text: str, mtime: float = 0.0) -> None:
        self.files[path], self.mtimes[path] = text, mtime

    def remove(self, path: str) -> None:
        self.files.pop(path, None)
        self.mtimes.pop(path, None)

    def list_notes(self) -> list[str]:
        return sorted(self.files)

    def list_attachments(self) -> list[str]:
        return sorted(self.attachments)

    def read(self, rel_path: str) -> str:
        if rel_path in self.unreadable:
            raise UnicodeDecodeError("utf-8", b"", 0, 1, "fake unreadable file")
        return self.files[rel_path]

    def mtime(self, rel_path: str) -> float:
        return self.mtimes[rel_path]


class FakeGraphStore:
    def __init__(self) -> None:
        self.notes: dict[str, NoteGraph] = {}
        self._previous: dict[str, str] = {}
        self.schema_calls = 0

    def ensure_schema(self) -> None:
        self.schema_calls += 1

    def note_hashes(self) -> dict[str, str]:
        return {path: g.hash for path, g in self.notes.items()}

    def previous_paths(self) -> dict[str, str]:
        return dict(self._previous)

    def upsert_note(self, graph: NoteGraph) -> None:
        self.notes[graph.path] = graph

    def relink(self, path: str, links: list[ResolvedLink]) -> None:
        self.notes[path] = replace(self.notes[path], links=tuple(links))

    def delete_note(self, path: str) -> None:
        self.notes.pop(path, None)
        self._previous = {key: target for key, target in self._previous.items() if target != path}
        for source, g in self.notes.items():              # links to the deleted note become gaps, keys kept
            if any(link.kind == "note" and link.target == path for link in g.links):
                self.notes[source] = replace(g, links=tuple(
                    replace(link, kind="missing", target=link.target_key or link.target_name)
                    if link.kind == "note" and link.target == path else link for link in g.links))

    def record_move(self, old: str, new: str) -> None:
        for key, target in self._previous.items():
            if target == old:
                self._previous[key] = new
        self._previous[note_key(old)] = new

    def sources_linking(self, keys: set[str], names: set[str]) -> set[str]:
        return {path for path, g in self.notes.items()
                if any(link.target_key in keys or link.target_name in names for link in g.links)}

    def gaps(self) -> list[Gap]:
        counts: dict[str, int] = {}
        for g in self.notes.values():
            for link in g.links:
                if link.kind == "missing":
                    counts[link.target] = counts.get(link.target, 0) + 1
        return sorted((Gap(t, c) for t, c in counts.items()), key=lambda gap: (-gap.count, gap.target))

    def orphans(self) -> list[str]:
        linked = {link.target for g in self.notes.values() for link in g.links
                  if link.kind == "note" and link.target != g.path}
        return sorted(set(self.notes) - linked)


class FakeVectorStore:
    def __init__(self) -> None:
        self.chunks: dict[str, EmbeddedChunk] = {}
        self.dim: int | None = None

    def ensure_collection(self, dim: int) -> None:
        self.dim = dim

    def upsert(self, chunks: list[EmbeddedChunk]) -> None:
        for chunk in chunks:
            self.chunks[chunk.id] = chunk

    def delete_note(self, path: str, except_hash: str | None = None) -> None:
        self.chunks = {cid: c for cid, c in self.chunks.items()
                       if c.note_path != path or (except_hash is not None and c.hash == except_hash)}

    def search(self, vector: list[float], k: int) -> list[Hit]:
        def cosine(a: tuple[float, ...]) -> float:
            dot = sum(x * y for x, y in zip(a, vector, strict=True))
            norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in vector))
            return dot / norm if norm else 0.0

        ranked = sorted(self.chunks.values(), key=lambda c: (-cosine(c.vector), c.id))
        return [Hit(c.id, c.note_path, c.heading_path, c.text, cosine(c.vector)) for c in ranked[:k]]


class FakeEmbedder:
    """Deterministic vectors from the text hash; `passages_embedded` counts the work (REQ-19)."""
    dim = 8

    def __init__(self) -> None:
        self.passages_embedded = 0

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [b - 127.5 for b in digest[: self.dim]]
        norm = math.sqrt(sum(x * x for x in raw))
        return [x / norm for x in raw]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        self.passages_embedded += len(texts)
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class FakeClock:
    def __init__(self, start: float = 1_000.0):
        self._now = start

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


class ScriptedLLM:
    """Returns queued completions in order (a str becomes a non-degraded answer) and records every call."""

    def __init__(self, *replies: str | Completion, provider: str = "google", model: str = "gemma-4-31b-it"):
        self._replies = list(replies)
        self._provider, self._model = provider, model
        self.calls: list[dict] = []

    def queue(self, *replies: str | Completion) -> None:
        self._replies.extend(replies)

    def complete(self, alias: str, messages: list[dict], *, json_schema: dict | None = None,
                 max_tokens: int | None = None) -> Completion:
        self.calls.append({"alias": alias, "messages": messages, "json_schema": json_schema,
                           "max_tokens": max_tokens})
        if not self._replies:
            raise AssertionError(f"ScriptedLLM has no reply queued for alias {alias!r}")
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, Completion):
            return reply
        return Completion(text=reply, provider=self._provider, model=self._model, degraded=False,
                          prompt_tokens=sum(len(str(m.get("content", "")).split()) for m in messages),
                          completion_tokens=len(reply.split()))
