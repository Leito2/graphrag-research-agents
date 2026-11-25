import os
import subprocess

import pytest

from researchadapters.fs_writer import FsNoteWriter
from researchcore.ports import NoteWriter
from researchcore.testing import FakeNoteWriter

OUT = "Research Output"


def test_req_55_writes_a_new_note_and_returns_its_vault_relative_path(tmp_path):
    rel = FsNoteWriter(tmp_path, OUT).write("2026-01-02 q.md", "# hi\nñ\n")
    assert rel == f"{OUT}/2026-01-02 q.md"
    assert (tmp_path / OUT / "2026-01-02 q.md").read_bytes() == "# hi\nñ\n".encode()


def test_req_12_name_collision_gets_numeric_suffix_and_never_touches_the_original(tmp_path):
    writer = FsNoteWriter(tmp_path, OUT)
    first = writer.write("n.md", "one")
    second = writer.write("n.md", "two")
    third = writer.write("n.md", "three")
    assert (first, second, third) == (f"{OUT}/n.md", f"{OUT}/n (2).md", f"{OUT}/n (3).md")
    assert (tmp_path / OUT / "n.md").read_bytes() == b"one"
    assert (tmp_path / OUT / "n (2).md").read_bytes() == b"two"
    assert (tmp_path / OUT / "n (3).md").read_bytes() == b"three"


def test_req_12_gives_up_after_fifty_names(tmp_path):
    writer = FsNoteWriter(tmp_path, OUT)
    for _ in range(50):
        writer.write("n.md", "x")
    with pytest.raises(FileExistsError):
        writer.write("n.md", "x")
    assert len(list((tmp_path / OUT).iterdir())) == 50


@pytest.mark.parametrize(
    "name", ["../x.md", "a/b.md", "a\\b.md", "C:\\x.md", "C:x.md", "x.txt", "x", "..", ".", "", ".md"]
)
def test_req_12_rejects_names_that_are_not_a_plain_md_file_name(tmp_path, name):
    with pytest.raises(ValueError):
        FsNoteWriter(tmp_path, OUT).write(name, "x")
    assert sorted(p.name for p in tmp_path.rglob("*")) in ([], [OUT])
    assert not (tmp_path / "x.md").exists()


def _link(link, target, kind):
    """Create a junction or symlink; skip the test when the OS does not allow it."""
    if kind == "junction":
        if os.name != "nt":
            pytest.skip("junctions exist only on Windows")
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if done.returncode != 0:
            pytest.skip("cannot create a junction here")
    else:
        try:
            os.symlink(target, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("cannot create a symlink here")


@pytest.mark.parametrize("kind", ["junction", "symlink"])
@pytest.mark.parametrize("nested", [False, True])
def test_req_12_rejects_an_output_folder_that_is_or_sits_under_a_link(tmp_path, kind, nested):
    vault, outside = tmp_path / "vault", tmp_path / "outside"
    vault.mkdir()
    outside.mkdir()
    if nested:
        _link(vault / "linked", outside, kind)
        output_dir = "linked/Research"
    else:
        _link(vault / OUT, outside, kind)
        output_dir = OUT
    with pytest.raises(ValueError):
        FsNoteWriter(vault, output_dir).write("x.md", "leak")
    assert list(outside.rglob("*")) == []


@pytest.mark.parametrize("output_dir", ["..", "../elsewhere", "a/../../elsewhere"])
def test_req_12_rejects_an_output_folder_that_resolves_outside_the_vault(tmp_path, output_dir):
    vault = tmp_path / "vault"
    vault.mkdir()
    with pytest.raises(ValueError):
        FsNoteWriter(vault, output_dir).write("x.md", "leak")
    assert sorted(p.name for p in tmp_path.rglob("*")) == ["vault"]


def test_req_12_creates_the_output_folder_and_its_subfolders_when_missing(tmp_path):
    rel = FsNoteWriter(tmp_path, "Research/Agent").write("x.md", "ok")
    assert rel == "Research/Agent/x.md"
    assert (tmp_path / "Research" / "Agent" / "x.md").read_text(encoding="utf-8") == "ok"


@pytest.mark.parametrize("make", [lambda tmp: FsNoteWriter(tmp, OUT), lambda tmp: FakeNoteWriter(OUT)])
def test_req_12_fake_note_writer_follows_the_same_contract_as_the_real_one(tmp_path, make):
    writer: NoteWriter = make(tmp_path)
    assert [writer.write("n.md", "a"), writer.write("n.md", "b")] == [f"{OUT}/n.md", f"{OUT}/n (2).md"]
