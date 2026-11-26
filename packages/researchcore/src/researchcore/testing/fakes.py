"""In-memory implementations of the ports, with the same observable behavior as the real adapters."""

import hashlib
import math
from dataclasses import replace

from researchcore.communities import Community, fingerprint, members_hash
from researchcore.indexing.model import EmbeddedChunk, Gap, Hit, NoteGraph, NoteInfo, ResolvedLink
from researchcore.ports import (
    Completion,
    NotExtractable,
    Page,
    SearchResult,
    SearchResults,
    SearchUnavailable,
)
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
        for source, g in self.notes.items():  # links to the deleted note become gaps, keys kept
            if any(link.kind == "note" and link.target == path for link in g.links):
                self.notes[source] = replace(
                    g,
                    links=tuple(
                        replace(link, kind="missing", target=link.target_key or link.target_name)
                        if link.kind == "note" and link.target == path
                        else link
                        for link in g.links
                    ),
                )

    def record_move(self, old: str, new: str) -> None:
        for key, target in self._previous.items():
            if target == old:
                self._previous[key] = new
        self._previous[note_key(old)] = new

    def sources_linking(self, keys: set[str], names: set[str]) -> set[str]:
        return {
            path
            for path, g in self.notes.items()
            if any(link.target_key in keys or link.target_name in names for link in g.links)
        }

    def gaps(self) -> list[Gap]:
        counts: dict[str, int] = {}
        for g in self.notes.values():
            for link in g.links:
                if link.kind == "missing":
                    counts[link.target] = counts.get(link.target, 0) + 1
        return sorted((Gap(t, c) for t, c in counts.items()), key=lambda gap: (-gap.count, gap.target))

    def orphans(self) -> list[str]:
        linked = {
            link.target
            for g in self.notes.values()
            for link in g.links
            if link.kind == "note" and link.target != g.path
        }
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
        self.chunks = {
            cid: c
            for cid, c in self.chunks.items()
            if c.note_path != path or (except_hash is not None and c.hash == except_hash)
        }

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


class FakeNoteWriter:
    """Keeps the written notes by file name, with the real writer's numeric-suffix rule."""

    def __init__(self, output_dir: str = "Research"):
        self.output_dir = output_dir
        self.notes: dict[str, str] = {}

    def write(self, name: str, text: str) -> str:
        stem, n, final = name.removesuffix(".md"), 1, name
        while final in self.notes:
            n += 1
            final = f"{stem} ({n}).md"
        self.notes[final] = text
        return f"{self.output_dir}/{final}"


class ScriptedLLM:
    """Returns queued completions in order (a str becomes a non-degraded answer) and records every call."""

    def __init__(self, *replies: str | Completion, provider: str = "google", model: str = "gemma-4-31b-it"):
        self._replies = list(replies)
        self._provider, self._model = provider, model
        self.calls: list[dict] = []

    def queue(self, *replies: str | Completion) -> None:
        self._replies.extend(replies)

    def complete(
        self,
        alias: str,
        messages: list[dict],
        *,
        json_schema: dict | None = None,
        max_tokens: int | None = None,
        untrusted: bool = False,
    ) -> Completion:
        self.calls.append(
            {
                "alias": alias,
                "messages": messages,
                "json_schema": json_schema,
                "max_tokens": max_tokens,
                "untrusted": untrusted,
            }
        )
        if not self._replies:
            raise AssertionError(f"ScriptedLLM has no reply queued for alias {alias!r}")
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, Completion):
            return reply
        return Completion(
            text=reply,
            provider=self._provider,
            model=self._model,
            degraded=False,
            prompt_tokens=sum(len(str(m.get("content", "")).split()) for m in messages),
            completion_tokens=len(reply.split()),
        )


class FakeWebSearch:
    """Scripted results by query; a query in `failing` raises `SearchUnavailable`; records every query."""

    def __init__(
        self,
        results: dict[str, list[SearchResult]] | None = None,
        unresponsive: tuple[str, ...] = (),
        failing: set[str] | None = None,
    ):
        self._results, self._unresponsive = dict(results or {}), list(unresponsive)
        self._failing = set(failing or ())
        self.queries: list[str] = []

    def search(self, query: str) -> SearchResults:
        self.queries.append(query)
        if query in self._failing:
            raise SearchUnavailable(f"search failed: {query}")
        return SearchResults(list(self._results.get(query, [])), list(self._unresponsive))


class FakePageFetcher:
    """Pages by URL; a URL in `failing` raises `NotExtractable(reason)`; records every fetch."""

    def __init__(self, pages: dict[str, Page], failing: dict[str, str] | None = None):
        self._pages, self._failing = dict(pages), dict(failing or {})
        self.fetched: list[str] = []

    def fetch(self, url: str) -> Page:
        self.fetched.append(url)
        if url in self._failing:
            raise NotExtractable(self._failing[url])
        if url not in self._pages:
            raise NotExtractable("not found")
        return self._pages[url]


class FakeGraphQuery:
    """GraphQuery over the in-memory graph and vector fakes; PageRank is approximated by incoming links."""

    def __init__(self, graph: FakeGraphStore, vectors: FakeVectorStore):
        self._graph, self._vectors = graph, vectors

    def _links(self) -> list[tuple[str, str]]:
        notes = self._graph.notes
        return [
            (s, link.target)
            for s, g in notes.items()
            for link in g.links
            if link.kind == "note" and link.target in notes and link.target != s
        ]

    def _incoming(self) -> dict[str, int]:
        counts = dict.fromkeys(self._graph.notes, 0)
        for _, target in self._links():
            counts[target] += 1
        return counts

    def neighbors(self, notes: list[str], per_note: int, via_tags: bool = False) -> dict[str, list[str]]:
        links, incoming = self._links(), self._incoming()
        result = {}
        for seed in notes:
            linked = {t for s, t in links if s == seed} | {s for s, t in links if t == seed}
            ranked = sorted(linked, key=lambda n: (incoming[n], n))
            if via_tags and seed in self._graph.notes:
                tags = set(self._graph.notes[seed].tags)
                shared = {p for p, g in self._graph.notes.items() if p != seed and tags & set(g.tags)}
                ranked += sorted(shared - set(ranked), key=lambda n: (incoming[n], n))
            result[seed] = ranked[:per_note]
        return result

    def chunks(self, notes: list[str]) -> list[EmbeddedChunk]:
        return [c for c in self._vectors.chunks.values() if c.note_path in notes]

    def backlinks(self, note: str, limit: int) -> list[str]:
        sources = {
            s
            for s, g in self._graph.notes.items()
            for link in g.links
            if link.kind == "note" and link.target == note and s != note
        }
        return sorted(sources)[:limit]

    def shortest_path(self, source: str, target: str, max_hops: int) -> list[str]:
        adjacent: dict[str, set[str]] = {}
        for s, t in self._links():
            adjacent.setdefault(s, set()).add(t)
            adjacent.setdefault(t, set()).add(s)
        paths = [[source]]
        for _ in range(max_hops):
            paths = [
                path + [n] for path in paths for n in sorted(adjacent.get(path[-1], ())) if n not in path
            ]
            if found := [path for path in paths if path[-1] == target]:
                return found[0]
        return []

    def orphans(self, limit: int) -> list[str]:
        return self._graph.orphans()[:limit]

    def unresolved(self, limit: int) -> list[Gap]:
        return self._graph.gaps()[:limit]

    def central(self, limit: int) -> list[tuple[str, float]]:
        ranked = sorted(self._incoming().items(), key=lambda item: (-item[1], item[0]))
        return [(path, float(count)) for path, count in ranked[:limit]]

    def notes_by_tag(self, tag: str, limit: int) -> list[str]:
        tagged = (
            path
            for path, g in self._graph.notes.items()
            if any(t == tag or t.startswith(tag + "/") for t in g.tags)
        )
        return sorted(tagged)[:limit]

    def note_infos(self, paths: list[str]) -> dict[str, NoteInfo]:
        notes = self._graph.notes
        return {p: NoteInfo(p, notes[p].title, notes[p].tags) for p in paths if p in notes}


class FakeCommunityStore:
    """Connected components of note-to-note links stand in for Leiden: same contract, simpler partition."""

    def __init__(self, graph: FakeGraphStore):
        self._graph = graph
        self._communities: list[Community] = []
        self._computed: str | None = None

    def fingerprint(self) -> str:
        return fingerprint(self._graph.note_hashes())

    def computed_fingerprint(self) -> str | None:
        return self._computed

    def compute(self, seed: int = 42) -> str:
        notes = self._graph.notes
        adjacent: dict[str, set[str]] = {}
        for source, g in notes.items():
            for link in g.links:
                if link.kind == "note" and link.target in notes and link.target != source:
                    adjacent.setdefault(source, set()).add(link.target)
                    adjacent.setdefault(link.target, set()).add(source)
        seen: set[str] = set()
        groups = []
        for start in sorted(adjacent):
            if start in seen:
                continue
            group, stack = set(), [start]
            while stack:
                node = stack.pop()
                if node not in group:
                    group.add(node)
                    stack.extend(adjacent[node] - group)
            seen |= group
            groups.append(tuple(sorted(group)))
        previous = {c.members_hash: c for c in self._communities if c.summary_is_current}
        self._communities = []
        for i, members in enumerate(sorted(groups)):
            digest = members_hash({p: notes[p].hash for p in members})
            old = previous.get(digest)
            self._communities.append(
                Community(
                    f"c{i}",
                    members,
                    digest,
                    old and old.summary,
                    old and old.summary_hash,
                    old and old.vector,
                )
            )
        self._computed = self.fingerprint()
        return self._computed

    def communities(self) -> list[Community]:
        return list(self._communities)

    def save_summary(self, community_id: str, summary: str, members_hash: str, vector: list[float]) -> None:
        self._communities = [
            replace(c, summary=summary, summary_hash=members_hash, vector=tuple(vector))
            if c.id == community_id
            else c
            for c in self._communities
        ]
