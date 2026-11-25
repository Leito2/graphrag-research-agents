"""The Indexer application service (design §6): decides what changes in the stores, through ports only.

Write order is the consistency mechanism (ADR-014): vectors first, then the graph with `Note.hash` last,
then the vectors of older versions. There is no cross-store transaction.
"""
from __future__ import annotations

import hashlib
import math
from typing import TYPE_CHECKING

from researchcore.indexing.delta import build_note_graph, resolve_links
from researchcore.indexing.events import Freshness, IndexReport, VaultEvent, VaultReport
from researchcore.indexing.model import EmbeddedChunk, NoteGraph, vector_id
from researchcore.vault.chunker import Chunk
from researchcore.vault.parser import ParsedNote, parse_note
from researchcore.vault.policy import IndexPolicy
from researchcore.vault.resolver import LinkResolver, ancestor_folders, note_key

if TYPE_CHECKING:
    from researchcore.ports import Clock, Embedder, GraphStore, VaultReader, VectorStore

EMBED_BATCH = 128             # chunks per embedder call in a full index: fills the ONNX batches across notes


class Indexer:
    def __init__(self, vault: VaultReader, graph: GraphStore, vectors: VectorStore, embedder: Embedder,
                 clock: Clock, policy: IndexPolicy):
        self._vault, self._graph, self._vectors = vault, graph, vectors
        self._embedder, self._clock, self._policy = embedder, clock, policy
        self._indexable: set[str] = set()      # notes that get indexed
        self._excluded: set[str] = set()       # notes the policy skips; links to them are not gaps
        self._loaded = False
        self._resolver: LinkResolver | None = None
        self._attachments: list[str] = []
        self._committed: dict[str, str] | None = None  # path -> committed hash, mirrors the graph's markers
        self._frontmatter_errors: set[str] = set()
        self._unreadable: set[str] = set()
        self._freshness: list[float] = []

    # ---- public API ------------------------------------------------------------------------------------

    def full_index(self) -> IndexReport:
        """Index every eligible note; notes whose hash is already committed are only relinked (REQ-19)."""
        report = IndexReport()
        self._graph.ensure_schema()
        self._vectors.ensure_collection(self._embedder.dim)
        scanned = self._scan(report)
        resolver = self._current_resolver()
        self._committed = committed = self._graph.note_hashes()
        changed = []
        for path, (text, digest, parsed) in scanned.items():
            if committed.get(path) == digest:
                self._graph.relink(path, list(resolve_links(parsed, resolver)))
                report.unchanged += 1
            else:
                changed.append((parsed, text, digest))
        self._write_notes(changed, resolver, report)
        for path in sorted(set(committed) - set(scanned) - set(report.unreadable)):
            self._drop(path)
            report.removed += 1
        return report

    def apply(self, event: VaultEvent) -> IndexReport:
        report = IndexReport()
        self._ensure_loaded()
        if event.kind in ("created", "modified"):
            self._ingest(event.path, report)
        elif event.kind == "deleted":
            self._remove(event.path, report)
        elif event.kind == "moved" and event.old_path:
            self._move(event.old_path, event.path, report)
        else:
            raise ValueError(f"unsupported event kind: {event.kind!r}")
        self._freshness.extend(f.seconds for f in report.freshness)
        return report

    def reconcile(self) -> IndexReport:
        """Catch up after downtime: apply every difference between the vault and the stores, then purge
        vectors whose hash is not the committed one (design 6.4)."""
        report = self.full_index()
        for path, digest in self._hashes().items():
            self._vectors.delete_note(path, except_hash=digest)
        return report

    def report(self, freshness_seconds: list[float] | None = None) -> VaultReport:
        """Gaps, orphans and problems. Freshness comes from `freshness_seconds` (the service's persisted
        history) or, by default, from the changes this indexer applied."""
        self._ensure_loaded()                      # a fresh process learns the vault's problems by scanning
        samples = sorted(self._freshness if freshness_seconds is None else freshness_seconds)

        def percentile(q: float) -> float | None:
            return samples[max(0, math.ceil(q * len(samples)) - 1)] if samples else None

        return VaultReport(
            notes=len(self._hashes()), gaps=self._graph.gaps(), orphans=self._graph.orphans(),
            frontmatter_errors=sorted(self._frontmatter_errors), unreadable=sorted(self._unreadable),
            freshness_p50=percentile(0.5), freshness_p95=percentile(0.95))

    # ---- state -----------------------------------------------------------------------------------------

    def _read(self, path: str, report: IndexReport) -> tuple[str, str] | None:
        try:
            text = self._vault.read(path)
        except (UnicodeDecodeError, OSError):
            report.unreadable.append(path)
            self._unreadable.add(path)
            return None
        self._unreadable.discard(path)
        return text, hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _scan(self, report: IndexReport) -> dict[str, tuple[str, str, ParsedNote]]:
        """Read every note, split them into indexable and excluded, and return the indexable ones."""
        scanned: dict[str, tuple[str, str, ParsedNote]] = {}
        self._frontmatter_errors, self._unreadable = set(), set()
        indexable: set[str] = set()
        excluded: set[str] = set()
        for path in self._vault.list_notes():
            if (got := self._read(path, report)) is None:
                continue
            text, digest = got
            parsed = parse_note(text, path)
            if self._policy.is_indexable(path, parsed.tags):
                indexable.add(path)
                scanned[path] = (text, digest, parsed)
                self._track_frontmatter(path, parsed, report)
            else:
                excluded.add(path)
        self._indexable, self._excluded, self._loaded = indexable, excluded, True
        self._attachments = self._vault.list_attachments()      # attachment events are not watched
        self._structure_changed()
        return scanned

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self._scan(IndexReport())

    def _current_resolver(self) -> LinkResolver:
        if self._resolver is None:
            self._resolver = LinkResolver(
                sorted(self._indexable), attachments=self._attachments,
                excluded=sorted(self._excluded), previous=self._graph.previous_paths())
        return self._resolver

    def _structure_changed(self) -> None:
        self._resolver = None

    def _hashes(self) -> dict[str, str]:
        if self._committed is None:
            self._committed = self._graph.note_hashes()
        return self._committed

    def _track_frontmatter(self, path: str, parsed: ParsedNote, report: IndexReport) -> None:
        self._frontmatter_errors.discard(path)
        if parsed.frontmatter_error:
            report.frontmatter_errors.append(path)
            self._frontmatter_errors.add(path)

    # ---- single-note operations ------------------------------------------------------------------------

    def _write_notes(self, notes: list[tuple[ParsedNote, str, str]], resolver: LinkResolver,
                     report: IndexReport) -> list[NoteGraph]:
        """Embed the chunks of several notes per call (about EMBED_BATCH), then write note by note."""
        written: list[NoteGraph] = []
        batch: list[tuple[NoteGraph, list[Chunk]]] = []
        for parsed, text, digest in notes:
            note_graph = build_note_graph(parsed, text, resolver, digest, self._vault.mtime(parsed.path))
            batch.append((note_graph, [c for s in note_graph.sections for c in s.chunks]))
            if sum(len(chunks) for _, chunks in batch) >= EMBED_BATCH:
                written += self._commit(batch, report)
                batch = []
        return written + (self._commit(batch, report) if batch else [])

    def _commit(self, batch: list[tuple[NoteGraph, list[Chunk]]], report: IndexReport) -> list[NoteGraph]:
        texts = [c.text for _, chunks in batch for c in chunks]
        vectors = iter(self._embedder.embed_passages(texts) if texts else [])
        for note_graph, chunks in batch:
            heading = {s.id: s.heading_path for s in note_graph.sections}
            self._vectors.upsert([
                EmbeddedChunk(id=vector_id(c.id, note_graph.hash), section_id=c.section_id,
                              note_path=note_graph.path, heading_path=heading[c.section_id],
                              hash=note_graph.hash, text=c.text, vector=tuple(next(vectors)))
                for c in chunks])
            self._graph.upsert_note(note_graph)                   # writes Note.hash last: the commit marker
            self._vectors.delete_note(note_graph.path, except_hash=note_graph.hash)
            self._hashes()[note_graph.path] = note_graph.hash
            report.indexed += 1
        return [note_graph for note_graph, _ in batch]

    def _drop(self, path: str) -> None:
        self._graph.delete_note(path)
        self._vectors.delete_note(path)
        self._hashes().pop(path, None)

    def _ingest(self, path: str, report: IndexReport) -> None:
        if (got := self._read(path, report)) is None:
            return
        text, digest = got
        parsed = parse_note(text, path)
        was_indexable = path in self._indexable
        if not self._policy.is_indexable(path, parsed.tags):
            self._indexable.discard(path)
            self._excluded.add(path)
            self._structure_changed()
            if path in self._hashes():
                self._drop(path)
                report.removed += 1
            if was_indexable:
                self._relink_sources({path}, report)
            return
        self._excluded.discard(path)
        self._indexable.add(path)
        self._track_frontmatter(path, parsed, report)
        if not was_indexable:
            self._structure_changed()
        if self._hashes().get(path) == digest:
            report.unchanged += 1
        else:
            for g in self._write_notes([(parsed, text, digest)], self._current_resolver(), report):
                now = self._clock.now()                           # freshness: from the save to retrievable
                report.freshness.append(Freshness(g.path, g.mtime, now, max(0.0, now - g.mtime)))
        if not was_indexable:
            self._relink_sources({path}, report)

    def _remove(self, path: str, report: IndexReport) -> None:
        self._forget(path, report)
        self._relink_sources({path}, report)

    def _forget(self, path: str, report: IndexReport) -> None:
        self._indexable.discard(path)
        self._excluded.discard(path)
        self._frontmatter_errors.discard(path)
        self._unreadable.discard(path)
        self._structure_changed()
        if path in self._hashes():
            self._drop(path)
            report.removed += 1

    def _move(self, old: str, new: str, report: IndexReport) -> None:
        known = self._indexable | self._excluded
        if old in known:
            self._move_note(old, new, report)
            return
        prefix = old.rstrip("/") + "/"
        inside = sorted(p for p in known if p.startswith(prefix))
        for path in inside:                                       # a folder move is one move per note
            self._move_note(path, new.rstrip("/") + "/" + path[len(prefix):], report)
        if not inside:
            self._ingest(new, report)                             # the old path was never seen: a create

    def _move_note(self, old: str, new: str, report: IndexReport) -> None:
        if old in self._indexable:
            self._graph.record_move(old, new)             # links written with the old name keep working
        self._forget(old, report)
        self._ingest(new, report)
        self._relink_sources({old}, report)           # the new path is known now, so old names resolve

    def _relink_sources(self, changed: set[str], report: IndexReport) -> None:
        """Rewrite the links of every note whose links could resolve differently now (design §6.3)."""
        resolver = self._current_resolver()
        keys, names = set(), set()
        for path in changed:
            key, name = resolver.link_key(path)
            keys.add(key)
            names.add(name)
            keys |= {note_key(folder) for folder in ancestor_folders(path)}
        for source in sorted(self._graph.sources_linking(keys, names) - changed):
            if source not in self._indexable or (got := self._read(source, report)) is None:
                continue
            self._graph.relink(source, list(resolve_links(parse_note(got[0], source), resolver)))
            report.relinked += 1
