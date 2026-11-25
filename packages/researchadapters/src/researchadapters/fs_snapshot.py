"""Snapshotter on disk (REQ-25 – REQ-27): note copies under EVAL_HOME, manifests in the repository.

EVAL_HOME must sit outside the repository and the vault: the copies hold note text, and the repository is
public.
"""

import json
from pathlib import Path

from researchadapters.fs_vault import iter_vault, on_disk
from researchcore.eval.snapshot import Manifest, build_manifest, text_hash


class OutsideRequired(ValueError):
    """EVAL_HOME points inside the repository or the vault."""


class FsSnapshotter:
    def __init__(self, eval_home: Path, manifests_dir: Path, forbidden: list[Path]):
        home = eval_home.resolve()
        for place in forbidden:
            if home == place.resolve() or home.is_relative_to(place.resolve()):
                raise OutsideRequired(
                    f"EVAL_HOME ({eval_home}) must be outside {place}: snapshots hold note text"
                )
        self._home, self._manifests = home, manifests_dir

    def notes_dir(self, snapshot_id: str) -> Path:
        return self._home / "snapshots" / snapshot_id / "notes"

    def _manifest_path(self, snapshot_id: str) -> Path:
        return self._manifests / f"{snapshot_id}.manifest.json"

    def create(self, notes: dict[str, str], date: str) -> Manifest:
        manifest = build_manifest(notes, date)
        root = self.notes_dir(manifest.snapshot_id)
        for path, text in notes.items():
            target = on_disk(root / path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        self._manifests.mkdir(parents=True, exist_ok=True)
        self._manifest_path(manifest.snapshot_id).write_text(
            json.dumps({"snapshot_id": manifest.snapshot_id, "notes": manifest.notes}, indent=1),
            encoding="utf-8",
        )
        return manifest

    def load_manifest(self, snapshot_id: str) -> Manifest:
        data = json.loads(self._manifest_path(snapshot_id).read_text(encoding="utf-8"))
        return Manifest(snapshot_id=data["snapshot_id"], notes=data["notes"])

    def current(self, snapshot_id: str) -> dict[str, str]:
        root = self.notes_dir(snapshot_id)
        return {
            path: text_hash(on_disk(root / path).read_text(encoding="utf-8")) for path in iter_vault(root, ())
        }
