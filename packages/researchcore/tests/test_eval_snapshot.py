import pytest

from researchcore.eval.snapshot import SnapshotChanged, build_manifest, eligible_notes, require_unchanged
from researchcore.testing import FakeVault
from researchcore.vault import IndexPolicy


def test_the_manifest_hashes_every_note_and_its_id_depends_on_the_content():
    m1 = build_manifest({"A.md": "alpha", "B.md": "beta"}, date="20261125")
    m2 = build_manifest({"A.md": "alpha", "B.md": "beta (edited)"}, date="20261125")
    assert set(m1.notes) == {"A.md", "B.md"} and all(len(h) == 64 for h in m1.notes.values())
    assert m1.snapshot_id.startswith("20261125-") and m1.snapshot_id != m2.snapshot_id
    assert build_manifest({"B.md": "beta", "A.md": "alpha"}, date="20261125") == m1      # order-free


def test_only_eligible_notes_enter_a_snapshot():
    vault = FakeVault({"A.md": "# A", "Private/P.md": "# P", "B.md": "# B\n#private x"})
    notes = eligible_notes(vault, IndexPolicy(exclude_folders=("Private",)))
    assert notes == {"A.md": "# A"}


def test_req_26_run_refuses_a_changed_snapshot():
    manifest = build_manifest({"A.md": "alpha", "B.md": "beta", "C.md": "gamma"}, date="20261125")
    current = dict(manifest.notes)
    require_unchanged(manifest, current)                                  # identical: fine
    current.pop("A.md")
    current["B.md"] = "0" * 64
    current["D.md"] = "1" * 64
    with pytest.raises(SnapshotChanged) as info:
        require_unchanged(manifest, current)
    diff = info.value.diff
    assert (diff.missing, diff.changed, diff.extra) == (["A.md"], ["B.md"], ["D.md"])
