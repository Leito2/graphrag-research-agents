import os

import pytest

from researchadapters.fs_vault import FsVault, iter_vault, read_note
from researchcore.ports import VaultReader


def test_iter_vault_is_recursive_and_skips_obsidian(tmp_path):
    (tmp_path / ".obsidian").mkdir()
    (tmp_path / ".obsidian" / "workspace.md").write_text("x", encoding="utf-8")
    (tmp_path / "01 - Area" / "Course").mkdir(parents=True)
    (tmp_path / "01 - Area" / "Course" / "00 - Welcome.md").write_text("# hi", encoding="utf-8")
    (tmp_path / "Root.md").write_text("# root", encoding="utf-8")
    assert iter_vault(tmp_path) == ["01 - Area/Course/00 - Welcome.md", "Root.md"]


def test_read_note_reads_nested_notes(tmp_path):
    (tmp_path / "Area" / "Course").mkdir(parents=True)
    (tmp_path / "Area" / "Course" / "Note.md").write_text("# probe", encoding="utf-8")
    assert read_note(tmp_path, "Area/Course/Note.md") == "# probe"


def test_fs_vault_implements_the_vault_reader_port(tmp_path):
    (tmp_path / "Note.md").write_text("# probe", encoding="utf-8")
    vault: VaultReader = FsVault(tmp_path)
    assert [vault.read(p) for p in vault.list_notes()] == ["# probe"]


def test_mtime_and_attachments(tmp_path):
    (tmp_path / ".obsidian").mkdir()
    (tmp_path / ".obsidian" / "app.json").write_text("{}", encoding="utf-8")
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "diagram.png").write_bytes(b"png")
    (tmp_path / "Note.md").write_text("# n", encoding="utf-8")
    vault = FsVault(tmp_path)
    assert vault.list_attachments() == ["img/diagram.png"]            # not notes, not .obsidian
    assert vault.mtime("Note.md") == (tmp_path / "Note.md").stat().st_mtime


@pytest.mark.skipif(os.name != "nt", reason="the 260-character limit is a Windows limit")
def test_notes_with_paths_over_260_characters_can_be_read_and_dated(tmp_path):
    deep = "/".join(["A very long course folder name that keeps going on and on"] * 4)
    rel = f"{deep}/01 - Advanced Client APIs - Local Mode, Named Vectors, Quantization, Scroll, Batch.md"
    assert len(str(tmp_path / rel)) > 260
    folder = "\\\\?\\" + str(tmp_path.resolve())          # the extended-length prefix: \\?\
    for part in deep.split("/"):                          # os.makedirs cannot walk a \\?\ path
        folder += "\\" + part
        os.mkdir(folder)
    with open(folder + "\\" + rel.rsplit("/", 1)[1], "w", encoding="utf-8") as f:
        f.write("# deep")
    vault = FsVault(tmp_path)
    assert vault.list_notes() == [rel]
    assert vault.read(rel) == "# deep" and vault.mtime(rel) > 0
