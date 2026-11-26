import json
import os

from researchadapters.results_fs import FsResults


def put(results_dir, name: str, mtime: int, **fields) -> None:
    path = results_dir / f"{name}.json"
    path.write_text(json.dumps({"run_id": name, "valid": True, **fields}), encoding="utf-8")
    os.utime(path, (mtime, mtime))


def test_req_77_latest_scored_is_the_newest_valid_run_of_the_mode(tmp_path):
    results_dir = tmp_path / "results"
    results_dir.mkdir()
    put(results_dir, "old", 100, mode="local")
    put(results_dir, "new", 300, mode="local")
    put(results_dir, "newest-but-invalid", 500, mode="local", valid=False)
    put(results_dir, "other-mode", 400, mode="vector")
    store = FsResults(tmp_path, results_dir)

    assert store.latest_scored("local")["run_id"] == "new"
    assert store.latest_scored("global") is None


def test_req_77_latest_scored_is_none_before_any_run(tmp_path):
    assert FsResults(tmp_path, tmp_path / "missing").latest_scored("vector") is None
