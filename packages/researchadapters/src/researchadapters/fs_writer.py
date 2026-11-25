"""Filesystem adapter for the NoteWriter port: the only write path into the vault (REQ-12, ADR-029)."""
import os
from pathlib import Path

from researchadapters.fs_vault import on_disk

MAX_NAMES = 50
_FORBIDDEN = set('/\\:*?"<>|\0')                # separators, drive and stream marks, Windows-reserved


def _is_link(path: Path) -> bool:
    return os.path.islink(path) or path.is_junction()


def _check_name(name: str) -> str:
    """The note's stem, or ValueError unless `name` is a plain `.md` file name."""
    stem = name[: -len(".md")]
    if not name.endswith(".md") or not stem.strip(". ") or _FORBIDDEN & set(name):
        raise ValueError(f"not a plain Markdown file name: {name!r}")
    return stem


class FsNoteWriter:
    def __init__(self, vault: Path, output_dir: str):
        self.vault, self.output_dir = vault, output_dir

    def _checked_folder(self) -> Path:
        """The output folder, or ValueError if it leaves the vault or any part of it is a link."""
        folder = self.vault / self.output_dir
        if not on_disk(folder).is_relative_to(on_disk(self.vault)):
            raise ValueError(f"output folder is outside the vault: {self.output_dir!r}")
        part = self.vault
        for name in Path(self.output_dir).parts:
            part = part / name
            if _is_link(part):
                raise ValueError(f"output folder goes through a symlink or junction: {part}")
        return folder

    def write(self, name: str, text: str) -> str:
        stem = _check_name(name)
        folder = self._checked_folder()
        on_disk(folder).mkdir(parents=True, exist_ok=True)
        for n in range(1, MAX_NAMES + 1):
            candidate = name if n == 1 else f"{stem} ({n}).md"
            try:
                with open(on_disk(folder / candidate), "x", encoding="utf-8", newline="\n") as f:
                    f.write(text)
            except FileExistsError:
                continue
            return f"{self.output_dir}/{candidate}"
        raise FileExistsError(f"{name}: {MAX_NAMES} names already taken in {self.output_dir}")
