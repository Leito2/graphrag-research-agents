import json
import os

import pytest

from evaluation.__main__ import main
from evaluation.wiring import EvalRuntime
from researchadapters.results_fs import FsResults

LONG_TEXT = "What does the note Area/Secret-Plan.md say about retrieval of hidden links in detail?"


def result(mode: str, correctness: float) -> dict:
    return {
        "run_id": f"v1-{mode}",
        "snapshot_id": "20261120",
        "set_version": "v1",
        "mode": mode,
        "aliases": {"answer": "smart", "judge": "judge"},
        "models": {"answer": ["gemma"], "judge": ["judge"]},
        "questions": 30,
        "per_type": {
            "lookup": {
                "questions": 30,
                "abstained": 0.1,
                "correctness": correctness,
                "citation_precision": 0.5,
            }
        },
        "abstention_f1": 0.7,
        "recall_at_10": None,
        "valid": True,
        # text that a run must never pass on to the summary
        "question": LONG_TEXT,
        "answer": LONG_TEXT,
        "invalid_reason": LONG_TEXT,
    }


@pytest.fixture
def setup(tmp_path):
    repo, results_dir = tmp_path / "repo", tmp_path / "repo" / "eval" / "results"
    results_dir.mkdir(parents=True)

    def build(settings):
        return EvalRuntime(
            settings, None, None, None, close=lambda: None, results=FsResults(tmp_path, results_dir)
        )

    def put(mode: str, correctness: float, mtime: int = 100) -> None:
        path = results_dir / f"{mode}-{mtime}.json"
        path.write_text(json.dumps(result(mode, correctness)), encoding="utf-8")
        os.utime(path, (mtime, mtime))

    env = {"VAULT_PATH": str(tmp_path / "vault"), "EVAL_HOME": str(tmp_path)}
    return build, env, repo, put


def summary(setup, *extra):
    build, env, repo, _ = setup
    return main(["summary", *extra], env=env, build=build, repo_root=repo)


def test_req_77_summary_writes_the_latest_run_of_each_mode(setup):
    _, _, repo, put = setup
    put("vector", 0.5)
    put("local", 0.1, mtime=100)
    put("local", 0.7, mtime=200)
    put("global", 0.4)

    assert summary(setup) == 0

    out = json.loads((repo / "docs" / "results" / "eval-summary.json").read_text(encoding="utf-8"))
    assert out["modes"]["local"]["per_type"]["lookup"]["correctness"] == 0.7
    assert out["modes"]["local"]["vs_b0"]["lookup"]["correctness"] == 20.0
    assert out["modes"]["global"]["vs_b0"]["lookup"]["correctness"] == -10.0


def test_req_77_summary_with_a_missing_mode_exits_2_and_writes_nothing(setup, capsys, tmp_path):
    _, _, repo, put = setup
    put("vector", 0.5)
    put("local", 0.6)
    target = tmp_path / "out" / "eval-summary.json"

    assert summary(setup, "--out", str(target)) == 2

    assert "global" in capsys.readouterr().err
    assert not target.exists() and not target.parent.exists()


def test_req_77_summary_holds_no_question_text_and_no_long_string(setup):
    _, _, repo, put = setup
    for mode in ("vector", "local", "global"):
        put(mode, 0.5)

    assert summary(setup) == 0

    path = repo / "docs" / "results" / "eval-summary.json"
    assert LONG_TEXT not in path.read_text(encoding="utf-8")

    def strings(node):
        if isinstance(node, str):
            yield node
        elif isinstance(node, dict):
            for key, value in node.items():
                yield from strings(key)
                yield from strings(value)
        elif isinstance(node, list):
            for value in node:
                yield from strings(value)

    assert max(len(s) for s in strings(json.loads(path.read_text(encoding="utf-8")))) <= 64
