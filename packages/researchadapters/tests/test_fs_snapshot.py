import json

import pytest

from researchadapters.caching_embedder import CachingEmbedder
from researchadapters.fs_snapshot import FsSnapshotter, OutsideRequired
from researchcore.testing import FakeEmbedder

NOTES = {"Area/A.md": "# A\nprivate study text about neo4j", "B.md": "# B\nmore personal notes"}


def snapshotter(tmp_path):
    repo, vault = tmp_path / "repo", tmp_path / "vault"
    repo.mkdir()
    vault.mkdir()
    return FsSnapshotter(
        tmp_path / "eval-home", manifests_dir=repo / "eval" / "snapshot", forbidden=[repo, vault]
    ), repo


def test_req_25_snapshot_outside_repo_and_vault_with_manifest(tmp_path):
    snap, repo = snapshotter(tmp_path)
    manifest = snap.create(NOTES, date="20261125")
    copied = tmp_path / "eval-home" / "snapshots" / manifest.snapshot_id / "notes" / "Area" / "A.md"
    assert copied.read_text(encoding="utf-8") == NOTES["Area/A.md"]
    assert snap.load_manifest(manifest.snapshot_id) == manifest
    assert snap.current(manifest.snapshot_id) == manifest.notes
    assert snap.notes_dir(manifest.snapshot_id) == copied.parents[1]


def test_req_25_eval_home_inside_the_repository_or_the_vault_is_refused(tmp_path):
    repo, vault = tmp_path / "repo", tmp_path / "vault"
    for forbidden in (repo, vault):
        with pytest.raises(OutsideRequired, match="EVAL_HOME"):
            FsSnapshotter(forbidden / "eval", manifests_dir=repo / "eval", forbidden=[repo, vault])


def test_req_27_repository_artifacts_contain_no_note_text(tmp_path):
    snap, repo = snapshotter(tmp_path)
    snap.create(NOTES, date="20261125")
    written = "".join(p.read_text(encoding="utf-8") for p in repo.rglob("*") if p.is_file())
    assert "Area/A.md" in written  # paths and hashes only
    assert not any(word in written for word in ("neo4j", "private study", "personal"))


def test_the_embedding_cache_embeds_each_text_once(tmp_path):
    inner = FakeEmbedder()
    cached = CachingEmbedder(inner, tmp_path / "cache", model="fake-8")
    first = cached.embed_passages(["one", "two"])
    second = cached.embed_passages(["two", "one", "three"])
    assert second[:2] == [first[1], first[0]]
    assert second[2] == pytest.approx(inner.embed_passages(["three"])[0], abs=1e-6)  # stored as float32
    assert inner.passages_embedded == 4  # one, two, three, plus the check above
    again = CachingEmbedder(FakeEmbedder(), tmp_path / "cache", model="fake-8")  # a new process, same disk
    assert again.embed_passages(["one"]) == [first[0]] and again.hits == 1 and again.misses == 0
    assert cached.dim == inner.dim and cached.embed_query("q") == inner.embed_query("q")


def test_req_35_results_keep_aggregates_in_the_repo_and_answers_outside(tmp_path):
    from researchadapters.results_fs import FsResults, flat_metrics
    from researchcore.eval.run import RunResult

    result = RunResult(
        "r1",
        "20261125-abcd",
        "v0",
        "vector",
        {"answer": "smart", "judge": "judge"},
        {"answer": ["gemma-4-31b-it"], "judge": ["gemma3:4b"]},
        2,
        {"one_hop": {"questions": 1, "correctness": 1.0, "citation_precision": None}},
        0.5,
        0.25,
        None,
        {"prompt": 10, "completion": 5},
    )
    rows = [{"id": "one_hop-001", "question": "What does my private note say?", "answer": "secret stuff"}]
    path = FsResults(tmp_path / "home", tmp_path / "repo" / "eval" / "results").write(result, rows)
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["per_type"]["one_hop"]["correctness"] == 1.0 and stored["valid"] is True
    assert "secret" not in path.read_text(encoding="utf-8")
    assert "secret stuff" in (tmp_path / "home" / "runs" / "r1" / "answers.jsonl").read_text(encoding="utf-8")
    assert flat_metrics(result) == {
        "abstention_f1": 0.5,
        "valid": 1.0,
        "recall_at_10": 0.25,
        "one_hop.questions": 1.0,
        "one_hop.correctness": 1.0,
    }


def test_req_47_the_latest_valid_b0_run_on_the_same_snapshot_set_and_alias_is_the_baseline(tmp_path):
    import os

    from researchadapters.results_fs import FsResults

    results = tmp_path / "results"
    results.mkdir()

    def write(name, mtime, **overrides):
        data = {
            "run_id": name,
            "mode": "vector",
            "valid": True,
            "snapshot_id": "s1",
            "set_version": "v0",
            "aliases": {"answer": "smart"},
            "per_type": {},
            **overrides,
        }
        path = results / f"{name}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        os.utime(path, (mtime, mtime))

    write("old", 100)
    write("new", 200)
    write("newer-but-invalid", 300, valid=False)
    write("newer-but-local", 400, mode="local")
    write("other-set", 500, set_version="v1")
    store = FsResults(tmp_path / "home", results)
    assert store.latest_baseline("s1", "v0", "smart")["run_id"] == "new"
    assert store.latest_baseline("s1", "v0", "smart_local") is None
