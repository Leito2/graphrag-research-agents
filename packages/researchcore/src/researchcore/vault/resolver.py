"""Wikilink resolution against the set of note paths, the way Obsidian does it (PLAN §3.1)."""
import posixpath
from collections.abc import Callable, Iterable
from pathlib import PurePosixPath


def note_key(path: str) -> str:
    """A note path or link target normalized: lower case, without `.md`. Every store keys on it."""
    return path.removesuffix(".md").lower()      # not with_suffix(): "LangGraph v0.2" keeps its dot


def ancestor_folders(path: str) -> tuple[str, ...]:
    """Every folder above a vault path, outermost first ("A/B/N.md" -> ("A", "A/B"))."""
    return tuple(str(p) for p in reversed(PurePosixPath(path).parents) if str(p) != ".")


def _shortest_first(paths: Iterable[str], name_of: Callable[[str], str]) -> dict[str, str]:
    """Name -> path; when several paths share a name the shallowest wins, like Obsidian."""
    index: dict[str, str] = {}
    for p in sorted(paths, key=lambda p: (p.count("/"), p)):
        index.setdefault(name_of(p), p)
    return index


def _folders_of(paths: Iterable[str]) -> dict[str, str]:
    return {folder.lower(): folder for p in paths for folder in ancestor_folders(p)}


def _stem(path: str) -> str:
    return PurePosixPath(path).stem.lower()


class LinkResolver:
    """Resolve wikilinks like Obsidian: exact vault path first, then basename (case-insensitive)."""

    def __init__(self, note_paths: list[str], attachments: list[str] | None = None,
                 excluded: list[str] | None = None, previous: dict[str, str] | None = None):
        excluded, attachments = excluded or [], attachments or []
        self._by_path = {note_key(p): p for p in note_paths}
        self._by_name = _shortest_first(note_paths, _stem)
        # Every ancestor folder: the vault links course folders directly ("[[06 - LLMs/19 - LiteLLM]]").
        self._folders = _folders_of(note_paths)
        live = set(note_paths)               # a rename target that was deleted later must not resolve
        self._previous = {note_key(old): new for old, new in (previous or {}).items() if new in live}
        self._previous_by_name = {name: self._previous[key] for name, key in
                                  _shortest_first(self._previous, lambda k: k.rsplit("/", 1)[-1]).items()}
        self._excluded_by_key = {note_key(e): e for e in excluded}
        self._excluded_by_name = _shortest_first(excluded, _stem)
        self._excluded_folders = _folders_of(excluded)
        self._attach_by_path = {a.lower(): a for a in attachments}
        self._attach_by_name = _shortest_first(attachments, lambda a: PurePosixPath(a).name.lower())

    @staticmethod
    def _absolute(target: str, source: str | None) -> str:
        """Relative links ("../Course/Note.md") are resolved against the linking note's folder."""
        if source and target.startswith(("./", "../")):
            joined = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
            return "" if joined.startswith("..") else joined
        return target

    # Each lookup takes a target already made absolute, so `classify` normalizes a link only once.

    def _note(self, target: str) -> str | None:
        clean = target.removesuffix(".md")
        key, bare = note_key(clean), "/" not in clean
        return (self._by_path.get(key) or (bare and self._by_name.get(key)) or self._previous.get(key)
                or (bare and self._previous_by_name.get(key)) or None)

    def _folder(self, target: str) -> str | None:
        return self._folders.get(target.strip("/").lower())

    def _attachment(self, target: str) -> str | None:
        key = target.lower()
        return self._attach_by_path.get(key) or ("/" not in key and self._attach_by_name.get(key)) or None

    def _excluded(self, target: str) -> str | None:
        clean = target.removesuffix(".md")
        key = note_key(clean)
        return (self._excluded_by_key.get(key) or ("/" not in clean and self._excluded_by_name.get(key))
                or self._excluded_folders.get(clean.strip("/").lower()))

    def resolve(self, target: str, source: str | None = None) -> str | None:
        absolute = self._absolute(target, source)
        return self._note(absolute) if absolute else None

    def resolve_folder(self, target: str, source: str | None = None) -> str | None:
        """Folder targets become links to a Folder node instead of MissingNote gaps."""
        absolute = self._absolute(target, source)
        return self._folder(absolute) if absolute else None

    def classify(self, target: str, source: str | None = None) -> tuple[str, str | None]:
        """What a wikilink points to: ("note" | "folder" | "attachment" | "excluded" | "missing", path)."""
        if absolute := self._absolute(target, source):
            for kind, lookup in (("note", self._note), ("folder", self._folder),
                                 ("attachment", self._attachment), ("excluded", self._excluded)):
                if hit := lookup(absolute):
                    return kind, hit
        return "missing", None

    def link_key(self, target: str, source: str | None = None) -> tuple[str, str]:
        """(target_key, target_name) stored on LINKS_TO: the indexer matches them to relink after a change."""
        absolute = self._absolute(target, source)
        name = posixpath.basename(target.removesuffix(".md")).lower()
        return (note_key(absolute) if absolute else ""), name
