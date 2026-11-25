"""Live vault watching (design §6.2, ADR-013): watchdog events in, debounced and coalesced VaultEvents out.

Editors save with temp-file-and-rename and bursts of writes, so a raw event stream is noisy. `translate` maps
one watchdog event to VaultEvents, and `EventCoalescer` turns the stream into one event per note once the
note has been quiet for the debounce delay.
"""
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

from researchcore.indexing import Indexer, IndexReport, VaultEvent

DEBOUNCE_SECONDS = 0.5


def _rel(root: Path, raw: str | bytes) -> str | None:
    """Vault-relative POSIX path, or None for anything outside the vault or inside a hidden folder."""
    try:
        parts = Path(raw if isinstance(raw, str) else raw.decode()).relative_to(root).parts
    except ValueError:
        return None
    if not parts or any(part.startswith(".") for part in parts):
        return None
    return "/".join(parts)


def _is_note(rel: str | None) -> bool:
    return rel is not None and rel.lower().endswith(".md")


def translate(root: Path, event: FileSystemEvent) -> list[VaultEvent]:
    src, dest = _rel(root, event.src_path), _rel(root, event.dest_path) if event.dest_path else None
    kind = event.event_type
    if event.is_directory:
        # Only a folder move matters: the notes inside have no events of their own on a rename.
        return [VaultEvent("moved", dest, old_path=src)] if kind == "moved" and src and dest else []
    if kind == "moved":
        if _is_note(src) and _is_note(dest):
            return [VaultEvent("moved", dest, old_path=src)]
        if _is_note(dest):
            return [VaultEvent("modified", dest)]            # temp-file-and-rename save
        return [VaultEvent("deleted", src)] if _is_note(src) else []
    if kind in ("created", "modified", "deleted") and _is_note(src):
        return [VaultEvent(kind, src)]
    return []


@dataclass
class _Pending:
    event: VaultEvent
    due: float


class EventCoalescer:
    """One pending event per path; every new event for a path restarts its debounce window."""

    def __init__(self, delay: float = DEBOUNCE_SECONDS):
        self._delay = delay
        self._pending: dict[str, _Pending] = {}
        self._lock = threading.Lock()

    def push(self, event: VaultEvent, now: float) -> None:
        with self._lock:
            due = now + self._delay
            if event.kind == "moved" and event.old_path:
                self._push_move(event, due)
            else:
                self._push_change(event, due)

    def _push_change(self, event: VaultEvent, due: float) -> None:
        path, current = event.path, self._pending.get(event.path)
        if current is None:
            self._pending[path] = _Pending(event, due)
            return
        before, now_kind = current.event.kind, event.kind
        if now_kind == "deleted":
            if before == "created":
                del self._pending[path]                              # it never existed for the index
                return
            if before == "moved" and (original := current.event.old_path):    # the original goes away too
                self._pending[original] = _Pending(VaultEvent("deleted", original), due)
            merged = event
        elif before == "created":
            merged = current.event                                   # created, then modified: still a create
        elif before == "moved" and now_kind == "modified":
            merged = current.event                                   # moved, then edited: a move re-reads it
        else:
            merged = VaultEvent("modified", path)                    # deleted+created and modified+modified
        self._pending[path] = _Pending(merged, due)

    def _push_move(self, event: VaultEvent, due: float) -> None:
        old, new = event.old_path, event.path
        earlier = self._pending.pop(old, None)
        if earlier and earlier.event.kind == "created":
            merged = VaultEvent("created", new)
        elif earlier and earlier.event.kind == "moved":
            merged = VaultEvent("moved", new, old_path=earlier.event.old_path)
        else:
            merged = event
        self._pending[new] = _Pending(merged, due)

    def pop_ready(self, now: float) -> list[VaultEvent]:
        with self._lock:
            ready = sorted(((p.due, path) for path, p in self._pending.items() if p.due <= now))
            return [self._pending.pop(path).event for _, path in ready]


class _Handler(FileSystemEventHandler):
    def __init__(self, root: Path, coalescer: EventCoalescer, clock: Callable[[], float]):
        self._root, self._coalescer, self._clock = root, coalescer, clock

    def on_any_event(self, event: FileSystemEvent) -> None:
        for vault_event in translate(self._root, event):
            self._coalescer.push(vault_event, self._clock())


class VaultWatcher:
    """Watches the vault and feeds the Indexer one event at a time, in order (a single worker)."""

    def __init__(self, root: Path, indexer: Indexer, observer: str = "native",
                 on_report: Callable[[VaultEvent, IndexReport], None] | None = None,
                 delay: float = DEBOUNCE_SECONDS, clock: Callable[[], float] = time.monotonic):
        self._root, self._indexer, self._on_report = root, indexer, on_report
        self._coalescer, self._clock = EventCoalescer(delay), clock
        self._observer = (PollingObserver if observer == "polling" else Observer)()
        self._observer.schedule(_Handler(root, self._coalescer, clock), str(root), recursive=True)

    def run(self, stop: threading.Event, tick: float = 0.1) -> None:
        self._observer.start()
        try:
            while not stop.wait(tick):
                self.drain()
        finally:
            self._observer.stop()
            self._observer.join()

    def drain(self) -> None:
        for event in self._coalescer.pop_ready(self._clock()):
            report = self._indexer.apply(event)
            if self._on_report:
                self._on_report(event, report)
