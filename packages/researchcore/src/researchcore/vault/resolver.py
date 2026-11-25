"""Wikilink resolution against the set of note paths, the way Obsidian does it (PLAN §3.1)."""
import posixpath
from pathlib import PurePosixPath


class LinkResolver:
    """Resolve wikilinks like Obsidian: exact vault path first, then basename (case-insensitive)."""

    def __init__(self, note_paths: list[str], attachments: list[str] | None = None,
                 excluded: list[str] | None = None, previous: dict[str, str] | None = None):
        self._by_path = {self._key(p): p for p in note_paths}
        # Every ancestor folder: the vault links course folders directly ("[[06 - LLMs/19 - LiteLLM]]").
        self._folders = {str(parent).lower(): str(parent)
                         for p in note_paths for parent in PurePosixPath(p).parents if str(parent) != "."}
        self._by_name: dict[str, list[str]] = {}
        for p in sorted(note_paths, key=lambda p: (p.count("/"), p)):   # shortest path wins, like Obsidian
            self._by_name.setdefault(PurePosixPath(p).stem.lower(), []).append(p)
        live = set(note_paths)               # a rename target that was deleted later must not resolve
        self._previous = {self._key(old): new for old, new in (previous or {}).items() if new in live}
        self._previous_by_name: dict[str, str] = {}
        for old in sorted(self._previous, key=lambda k: (k.count("/"), k)):
            self._previous_by_name.setdefault(old.rsplit("/", 1)[-1], self._previous[old])
        self._excluded_by_key = {self._key(e): e for e in excluded or []}
        self._excluded_by_name: dict[str, str] = {}
        for e in sorted(excluded or [], key=lambda e: (e.count("/"), e)):
            self._excluded_by_name.setdefault(PurePosixPath(e).stem.lower(), e)
        self._excluded_folders = {str(parent).lower(): str(parent)
                                  for e in excluded or [] for parent in PurePosixPath(e).parents
                                  if str(parent) != "."}
        self._attach_by_path = {a.lower(): a for a in attachments or []}
        self._attach_by_name: dict[str, str] = {}
        for a in sorted(attachments or [], key=lambda a: (a.count("/"), a)):
            self._attach_by_name.setdefault(PurePosixPath(a).name.lower(), a)

    @staticmethod
    def _key(path: str) -> str:
        return path.removesuffix(".md").lower()      # not with_suffix(): "LangGraph v0.2" keeps its dot

    @staticmethod
    def _absolute(target: str, source: str | None) -> str:
        """Relative links ("../Course/Note.md") are resolved against the linking note's folder."""
        if source and target.startswith(("./", "../")):
            joined = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
            return "" if joined.startswith("..") else joined
        return target

    def resolve(self, target: str, source: str | None = None) -> str | None:
        target = self._absolute(target, source)
        if not target:
            return None
        clean = target.removesuffix(".md")
        if hit := self._by_path.get(self._key(clean)):
            return hit
        if "/" not in clean and (candidates := self._by_name.get(clean.lower())):
            return candidates[0]
        if hit := self._previous.get(self._key(clean)):
            return hit
        if "/" not in clean:
            return self._previous_by_name.get(clean.lower())
        return None

    def resolve_folder(self, target: str, source: str | None = None) -> str | None:
        """Folder targets become links to a Folder node instead of MissingNote gaps."""
        target = self._absolute(target, source)
        return self._folders.get(target.strip("/").lower()) if target else None

    def classify(self, target: str, source: str | None = None) -> tuple[str, str | None]:
        """What a wikilink points to: ("note" | "folder" | "missing", path)."""
        if note := self.resolve(target, source):
            return "note", note
        if folder := self.resolve_folder(target, source):
            return "folder", folder
        if attachment := self._resolve_attachment(target, source):
            return "attachment", attachment
        if excluded := self._resolve_excluded(target, source):
            return "excluded", excluded
        return "missing", None

    def _resolve_attachment(self, target: str, source: str | None) -> str | None:
        target = self._absolute(target, source)
        if not target:
            return None
        key = target.lower()
        return self._attach_by_path.get(key) or (self._attach_by_name.get(key) if "/" not in key else None)

    def _resolve_excluded(self, target: str, source: str | None) -> str | None:
        target = self._absolute(target, source)
        if not target:
            return None
        clean = target.removesuffix(".md")
        key = self._key(clean)
        if hit := self._excluded_by_key.get(key):
            return hit
        if "/" not in clean and (hit := self._excluded_by_name.get(key)):
            return hit
        return self._excluded_folders.get(clean.strip("/").lower())

    def link_key(self, target: str, source: str | None = None) -> tuple[str, str]:
        """(target_key, target_name) stored on LINKS_TO: the indexer matches them to relink after a change."""
        absolute = self._absolute(target, source)
        name = posixpath.basename(target.removesuffix(".md")).lower()
        return (self._key(absolute) if absolute else ""), name
