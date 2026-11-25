"""The Indexer application service (design §6): decides what changes in the stores, through ports only.

Write order is the consistency mechanism (ADR-014): vectors first, then the graph with `Note.hash` last,
then the vectors of older versions. There is no cross-store transaction.
"""
from __future__ import annotations

import hashlib
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from researchcore.indexing.delta import build_note_graph, resolve_links
from researchcore.indexing.events import IndexReport, VaultEvent
from researchcore.indexing.model import EmbeddedChunk
from researchcore.vault.parser import ParsedNote, parse_note
from researchcore.vault.policy import IndexPolicy
from researchcore.vault.resolver import LinkResolver

if TYPE_CHECKING:
    from researchcore.ports import Clock, Embedder, GraphStore, VaultReader, VectorStore


class Indexer:
    def __init__(self, vault: VaultReader, graph: GraphStore, vectors: VectorStore, embedder: Embedder,
                 clock: Clock, policy: IndexPolicy):
        self._vault, self._graph, self._vectors = vault, graph, vectors
        self._embedder, self._clock, self._policy = embedder, clock, policy
        self._indexable: set[str] = set()      # notes that get indexed
        self._excluded: set[str] = set()       # notes the policy skips; links to them are not gaps
        self._loaded = False
        self._resolver: LinkResolver | None = None

    # ---- public API ------------------------------------------------------------------------------------

    def full_index(self) -> IndexReport:
        """Index every eligible note; notes whose hash is already committed are only relinked (REQ-19)."""
        report = IndexReport()
        self._graph.ensure_schema()
        self._vectors.ensure_collection(self._embedder.dim)
        scanned = self._scan(report)
        resolver = self._current_resolver()
        committed = self._graph.note_hashes()
        for path, (text, digest, parsed) in scanned.items():
            if committed.get(path) == digest:
                self._graph.relink(path, list(resolve_links(parsed, resolver)))
                report.unchanged += 1
            else:
                self._write_note(parsed, text, digest, resolver, report)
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
        else:
            raise ValueError(f"unsupported event kind: {event.kind!r}")
        return report

    # ---- state -----------------------------------------------------------------------------------------

    def _read(self, path: str, report: IndexReport) -> tuple[str, str] | None:
        try:
            text = self._vault.read(path)
        except (UnicodeDecodeError, OSError):
            report.unreadable.append(path)
            return None
        return text, hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _scan(self, report: IndexReport) -> dict[str, tuple[str, str, ParsedNote]]:
        """Read every note, split them into indexable and excluded, and return the indexable ones."""
        scanned: dict[str, tuple[str, str, ParsedNote]] = {}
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
                if parsed.frontmatter_error:
                    report.frontmatter_errors.append(path)
            else:
                excluded.add(path)
        self._indexable, self._excluded, self._loaded, self._resolver = indexable, excluded, True, None
        return scanned

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self._scan(IndexReport())

    def _current_resolver(self) -> LinkResolver:
        if self._resolver is None:
            self._resolver = LinkResolver(
                sorted(self._indexable), attachments=self._vault.list_attachments(),
                excluded=sorted(self._excluded), previous=self._graph.previous_paths())
        return self._resolver

    def _structure_changed(self) -> None:
        self._resolver = None

    # ---- single-note operations ------------------------------------------------------------------------

    def _write_note(self, parsed: ParsedNote, text: str, digest: str, resolver: LinkResolver,
                    report: IndexReport) -> None:
        note_graph = build_note_graph(parsed, text, resolver, digest, self._vault.mtime(parsed.path))
        chunks = [c for s in note_graph.sections for c in s.chunks]
        vectors = self._embedder.embed_passages([c.text for c in chunks]) if chunks else []
        heading = {s.id: s.heading_path for s in note_graph.sections}
        embedded = [EmbeddedChunk(id=f"{c.id}@{digest[:12]}", section_id=c.section_id, note_path=parsed.path,
                                  heading_path=heading[c.section_id], hash=digest, text=c.text,
                                  vector=tuple(v)) for c, v in zip(chunks, vectors, strict=True)]
        self._vectors.upsert(embedded)
        self._graph.upsert_note(note_graph)                       # writes Note.hash last: the commit marker
        self._vectors.delete_note(parsed.path, except_hash=digest)
        report.indexed += 1

    def _drop(self, path: str) -> None:
        self._graph.delete_note(path)
        self._vectors.delete_note(path)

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
            if path in self._graph.note_hashes():
                self._drop(path)
                report.removed += 1
            if was_indexable:
                self._relink_sources({path}, report)
            return
        self._excluded.discard(path)
        self._indexable.add(path)
        if parsed.frontmatter_error:
            report.frontmatter_errors.append(path)
        if not was_indexable:
            self._structure_changed()
        if self._graph.note_hashes().get(path) == digest:
            report.unchanged += 1
        else:
            self._write_note(parsed, text, digest, self._current_resolver(), report)
        if not was_indexable:
            self._relink_sources({path}, report)

    def _remove(self, path: str, report: IndexReport) -> None:
        self._indexable.discard(path)
        self._excluded.discard(path)
        self._structure_changed()
        if path in self._graph.note_hashes():
            self._drop(path)
            report.removed += 1
        self._relink_sources({path}, report)

    def _relink_sources(self, changed: set[str], report: IndexReport) -> None:
        """Rewrite the links of every note whose links could resolve differently now (design §6.3)."""
        resolver = self._current_resolver()
        keys, names = set(), set()
        for path in changed:
            key, name = resolver.link_key(path)
            keys.add(key)
            names.add(name)
            keys |= {resolver.link_key(str(p))[0] for p in PurePosixPath(path).parents if str(p) != "."}
        for source in sorted(self._graph.sources_linking(keys, names) - changed):
            if source not in self._indexable or (got := self._read(source, report)) is None:
                continue
            self._graph.relink(source, list(resolve_links(parse_note(got[0], source), resolver)))
            report.relinked += 1
