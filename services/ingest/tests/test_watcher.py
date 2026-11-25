from pathlib import Path

from watchdog.events import (
    DirMovedEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
)

from ingest.watcher import EventCoalescer, translate
from researchcore.indexing import VaultEvent

ROOT = Path("C:/vault") if Path("C:/").exists() else Path("/vault")


def feed(coalescer, events, now):
    for watchdog_event in events:
        for event in translate(ROOT, watchdog_event):
            coalescer.push(event, now)


def p(rel):
    return str(ROOT / rel)


def test_req_02_temp_file_and_rename_save_becomes_one_event():
    c = EventCoalescer(delay=0.5)
    feed(c, [FileCreatedEvent(p("A.md.tmp")), FileModifiedEvent(p("A.md.tmp")),
             FileMovedEvent(p("A.md.tmp"), p("A.md")), FileModifiedEvent(p("A.md"))], now=0.0)
    assert c.pop_ready(0.4) == []                                  # still inside the debounce window
    assert c.pop_ready(0.6) == [VaultEvent("modified", "A.md")]
    assert c.pop_ready(5.0) == []


def test_delete_then_create_is_a_modification():
    c = EventCoalescer()
    feed(c, [FileDeletedEvent(p("A.md")), FileCreatedEvent(p("A.md"))], now=0.0)
    assert c.pop_ready(1.0) == [VaultEvent("modified", "A.md")]


def test_bursts_coalesce_and_each_new_event_restarts_the_window():
    c = EventCoalescer(delay=0.5)
    for i in range(5):
        feed(c, [FileModifiedEvent(p("A.md"))], now=i * 0.4)       # 0.0, 0.4, ... 1.6
    assert c.pop_ready(1.9) == []                                  # 0.3 s since the last one
    assert c.pop_ready(2.2) == [VaultEvent("modified", "A.md")]


def test_created_then_modified_is_a_create_and_created_then_deleted_is_nothing():
    c = EventCoalescer()
    feed(c, [FileCreatedEvent(p("New.md")), FileModifiedEvent(p("New.md")),
             FileCreatedEvent(p("Temp.md")), FileDeletedEvent(p("Temp.md"))], now=0.0)
    assert c.pop_ready(1.0) == [VaultEvent("created", "New.md")]


def test_moved_events_keep_both_paths_for_notes_and_folders():
    c = EventCoalescer()
    feed(c, [FileMovedEvent(p("A.md"), p("Sub/B.md")), DirMovedEvent(p("Course"), p("Renamed"))], now=0.0)
    assert sorted(c.pop_ready(1.0), key=lambda e: e.path) == [
        VaultEvent("moved", "Renamed", old_path="Course"),
        VaultEvent("moved", "Sub/B.md", old_path="A.md"),
    ]


def test_a_move_after_a_create_is_a_create_at_the_new_path_and_a_move_then_delete_deletes_the_original():
    c = EventCoalescer()
    feed(c, [FileCreatedEvent(p("A.md")), FileMovedEvent(p("A.md"), p("B.md"))], now=0.0)
    assert c.pop_ready(1.0) == [VaultEvent("created", "B.md")]
    feed(c, [FileMovedEvent(p("C.md"), p("D.md")), FileDeletedEvent(p("D.md"))], now=2.0)
    assert sorted(c.pop_ready(3.0), key=lambda e: e.path) == [VaultEvent("deleted", "C.md"),
                                                              VaultEvent("deleted", "D.md")]


def test_only_markdown_notes_outside_hidden_folders_are_watched():
    assert translate(ROOT, FileModifiedEvent(p("image.png"))) == []
    assert translate(ROOT, FileModifiedEvent(p(".obsidian/workspace.md"))) == []
    nested = translate(ROOT, FileModifiedEvent(p("Area/Course/Note.md")))
    assert nested == [VaultEvent("modified", "Area/Course/Note.md")]
    assert translate(ROOT, FileModifiedEvent(str(Path("D:/elsewhere/Note.md")))) == []     # outside the vault
