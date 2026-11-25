"""Filesystem adapter for the VaultReader port: the only code that touches the vault on disk.

The vault is read-only (ADR-003); writes to RESEARCH_OUTPUT_DIR get their own adapter (M5).
"""
import os
from pathlib import Path, PurePosixPath

_PREFIX = "\\\\?\\"                         # the Windows extended-length path prefix: \\?\


def _on_disk(path: Path) -> Path:
    """Every disk access goes through here: on Windows, vault paths often exceed the 260-character limit."""
    resolved = path.resolve()
    if os.name == "nt" and not str(resolved).startswith(_PREFIX):
        return Path(_PREFIX + str(resolved))
    return resolved


def read_note(root: Path, rel_path: str) -> str:
    return _on_disk(root / rel_path).read_text(encoding="utf-8")


def _iter_files(root: Path, pattern: str, exclude: tuple[str, ...], keep=lambda p: True) -> list[str]:
    base = _on_disk(root)
    files = []
    for p in base.rglob(pattern):
        rel = p.relative_to(base).as_posix()
        if keep(p) and not any(part in exclude for part in PurePosixPath(rel).parts):
            files.append(rel)
    return sorted(files)


def iter_vault(root: Path, exclude: tuple[str, ...] = (".obsidian",)) -> list[str]:
    """Vault-relative POSIX paths of every Markdown note under one folder (recursive)."""
    return _iter_files(root, "*.md", exclude)


def iter_attachments(root: Path, exclude: tuple[str, ...] = (".obsidian",)) -> list[str]:
    """Vault-relative POSIX paths of every non-note file (images, PDFs...), the targets of ![[embeds]]."""
    return _iter_files(root, "*", exclude, keep=lambda p: p.is_file() and p.suffix.lower() != ".md")


class FsVault:
    """VaultReader over one folder on disk."""

    def __init__(self, root: Path, exclude: tuple[str, ...] = (".obsidian",)):
        self.root, self.exclude = root, exclude

    def list_notes(self) -> list[str]:
        return iter_vault(self.root, self.exclude)

    def read(self, rel_path: str) -> str:
        return read_note(self.root, rel_path)

    def list_attachments(self) -> list[str]:
        return iter_attachments(self.root, self.exclude)

    def mtime(self, rel_path: str) -> float:
        return _on_disk(self.root / rel_path).stat().st_mtime
