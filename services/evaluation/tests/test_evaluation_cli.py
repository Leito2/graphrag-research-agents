import json

import pytest

from evaluation.__main__ import main
from evaluation.wiring import EvalRuntime
from researchadapters.fs_sets import FsSets
from researchadapters.fs_snapshot import FsSnapshotter
from researchadapters.results_fs import FsResults
from researchcore.indexing import Indexer
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.retrieval import LocalRetriever, VectorRetriever
from researchcore.testing import (
    FakeClock,
    FakeCommunityStore,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeVault,
    FakeVectorStore,
    ScriptedLLM,
)
from researchcore.vault import IndexPolicy


def ring(n: int = 20) -> dict[str, str]:
    return {
        f"Area/N{i}.md": f"# N{i}\nIntro.\n\nThis builds on [[N{(i + 1) % n}]] in detail.\n" for i in range(n)
    }


@pytest.fixture
def setup(tmp_path):
    repo, vault_dir = tmp_path / "repo", tmp_path / "vault"
    repo.mkdir()
    vault_dir.mkdir()
    files = {**ring(), "Private/Secret.md": "# S\nnever copied"}
    graph, vectors, embedder = FakeGraphStore(), FakeVectorStore(), FakeEmbedder()

    def build(settings):
        snap = FsSnapshotter(settings.eval_home, repo / "eval" / "snapshot", forbidden=[repo, vault_dir])

        def eval_indexer(folder):
            from researchadapters.fs_vault import FsVault

            return Indexer(FsVault(folder), graph, vectors, embedder, FakeClock(), IndexPolicy())

        llm = ScriptedLLM(provider="groq", model="openai/gpt-oss-20b")
        llm.queue(*[json.dumps({"question": f"Q{i}?", "answer": f"A{i}."}) for i in range(200)])
        return EvalRuntime(
            settings,
            FakeVault(files),
            snap,
            eval_indexer,
            close=lambda: None,
            sets=FsSets(settings.eval_home, repo / "eval" / "sets"),
            vault_llm=lambda: VaultAwareLLM(llm, CloudPolicy(consent=True)),
            coverage=lambda: lambda question: False,
            retriever=lambda mode: (
                VectorRetriever(vectors, embedder)
                if mode == "vector"
                else LocalRetriever(
                    vectors, embedder, FakeGraphQuery(graph, vectors), via_tags=mode == "local+tags"
                )
            ),
            graph_tools=lambda: (FakeCommunityStore(graph), FakeGraphQuery(graph, vectors), embedder),
            results=FsResults(settings.eval_home, repo / "eval" / "results"),
        )

    env = {"VAULT_PATH": str(vault_dir), "VAULT_EXCLUDE": "Private", "EVAL_HOME": str(tmp_path / "home")}
    return build, env, repo, tmp_path / "home", graph


def run(setup, argv, capsys):
    build, env, repo, *_ = setup
    code = main(argv, env=env, build=build, repo_root=repo)
    return code, capsys.readouterr().out


def test_snapshot_hidden_links_and_index_build_the_test_bed(setup, capsys):
    _, _, repo, home, graph = setup
    code, out = run(setup, ["snapshot", "--date", "20261125"], capsys)
    snapshot_id = out.split()[1].rstrip(":")
    assert code == 0 and "20 notes" in out  # the private folder is not copied
    code, out = run(setup, ["hidden-links", "--snapshot", snapshot_id, "--seed", "3"], capsys)
    assert code == 0 and "hidden 2 links" in out
    meta = json.loads((repo / "eval" / "snapshot" / f"{snapshot_id}.hidden.json").read_text(encoding="utf-8"))
    assert meta == {"snapshot_id": snapshot_id, "seed": 3, "fraction": 0.1, "hidden_links": 2}
    assert (home / "snapshots" / snapshot_id / "hidden_links.jsonl").exists()
    code, out = run(setup, ["index", "--snapshot", snapshot_id], capsys)
    assert code == 0 and "indexed 20" in out and len(graph.notes) == 20


def test_req_26_commands_refuse_a_changed_snapshot(setup, capsys):
    _, _, _, home, _ = setup
    _, out = run(setup, ["snapshot", "--date", "20261125"], capsys)
    snapshot_id = out.split()[1].rstrip(":")
    (home / "snapshots" / snapshot_id / "notes" / "Area" / "N0.md").write_text("edited", encoding="utf-8")
    with pytest.raises(Exception, match="no longer matches its manifest"):
        run(setup, ["index", "--snapshot", snapshot_id], capsys)


def test_the_gateway_key_never_shows_in_settings(tmp_path):
    from evaluation.settings import EvalSettings

    s = EvalSettings.from_env({"VAULT_PATH": "/v", "LLM_GATEWAY_KEY": "gw_agents-p4_topsecret"}, tmp_path)
    assert s.gateway_key == "gw_agents-p4_topsecret" and "topsecret" not in repr(s)
    assert (s.answer_alias, s.judge_alias, s.generator_alias, s.local_alias) == (
        "smart",
        "judge",
        "fast",
        "smart_local",
    )


def test_the_gateway_retry_delays_default_to_30_60_120_seconds_when_the_variable_is_unset(tmp_path):
    from evaluation.settings import EvalSettings

    assert EvalSettings.from_env({"VAULT_PATH": "/v"}, tmp_path).gateway_retry_delays == (30, 60, 120)


def test_an_empty_gateway_retry_delays_variable_means_no_retry(tmp_path):
    from evaluation.settings import EvalSettings

    for blank in ("", "  "):
        env = {"VAULT_PATH": "/v", "LLM_GATEWAY_RETRY_DELAYS": blank}
        assert EvalSettings.from_env(env, tmp_path).gateway_retry_delays == ()


def test_the_gateway_retry_delays_are_read_as_comma_separated_seconds(tmp_path):
    from evaluation.settings import EvalSettings

    env = {"VAULT_PATH": "/v", "LLM_GATEWAY_RETRY_DELAYS": "5, 10"}
    assert EvalSettings.from_env(env, tmp_path).gateway_retry_delays == (5.0, 10.0)


def test_req_30_31_generate_review_and_apply_verdicts(setup, capsys):
    _, _, repo, home, _ = setup
    _, out = run(setup, ["snapshot", "--date", "20261125"], capsys)
    snapshot_id = out.split()[1].rstrip(":")
    run(setup, ["hidden-links", "--snapshot", snapshot_id], capsys)
    code, out = run(
        setup, ["generate", "--snapshot", snapshot_id, "--version", "v0", "--total", "20"], capsys
    )
    assert code == 0 and "20 questions" in out
    code, out = run(setup, ["review", "--version", "v0"], capsys)
    review = home / "sets" / "v0" / "review.jsonl"
    assert code == 0 and review.exists() and "review 5 questions" in out  # 10% of 20, but one per type
    rows = [json.loads(line) for line in review.read_text(encoding="utf-8").splitlines()]
    with pytest.raises(Exception, match="5 of 5 sampled questions have no review"):
        run(setup, ["review", "--version", "v0"], capsys)  # REQ-30: no metrics before review
    for row in rows:
        row["verdict"] = "ok"
    rows[1]["verdict"] = "wrong"
    review.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    code, out = run(setup, ["review", "--version", "v0"], capsys)
    meta = json.loads((repo / "eval" / "sets" / "v0.meta.json").read_text(encoding="utf-8"))
    assert code == 0 and meta["kept"] == 19 and meta["reviewed"] == 5  # REQ-31: the wrong one is dropped
    assert not any("Q1?" in p.read_text(encoding="utf-8") for p in (repo / "eval").rglob("*.json"))  # REQ-27


def test_run_scores_one_mode_and_flags_a_shared_model_family(setup, capsys):
    _, _, repo, home, _ = setup
    _, out = run(setup, ["snapshot", "--date", "20261125"], capsys)
    snapshot_id = out.split()[1].rstrip(":")
    for argv in (
        ["hidden-links", "--snapshot", snapshot_id],
        ["index", "--snapshot", snapshot_id],
        ["generate", "--snapshot", snapshot_id, "--version", "v0", "--total", "20"],
        ["review", "--version", "v0"],
    ):
        run(setup, argv, capsys)
    review = home / "sets" / "v0" / "review.jsonl"
    rows = [{**json.loads(line), "verdict": "ok"} for line in review.read_text(encoding="utf-8").splitlines()]
    review.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    code, out = run(setup, ["run", "--snapshot", snapshot_id, "--version", "v0", "--run-id", "r1"], capsys)
    assert code == 1 and "INVALID" in out and "family" in out  # the fake answers with the generator's family
    result = json.loads((repo / "eval" / "results" / "r1.json").read_text(encoding="utf-8"))
    assert result["questions"] == 20 and result["mode"] == "vector" and result["recall_at_10"] is not None
    assert (home / "runs" / "r1" / "answers.jsonl").exists()


def test_communities_are_computed_and_summarized_on_the_eval_index(setup, capsys):
    _, out = run(setup, ["snapshot", "--date", "20261125"], capsys)
    snapshot_id = out.split()[1].rstrip(":")
    run(setup, ["hidden-links", "--snapshot", snapshot_id], capsys)
    run(setup, ["index", "--snapshot", snapshot_id], capsys)
    code, out = run(setup, ["communities", "--snapshot", snapshot_id], capsys)
    assert (
        code == 0 and "communities: 1; summarized 1, reused 0, failed 0" in out
    )  # the ring is one community


def test_local_mode_runs_and_says_when_there_is_no_valid_b0_to_compare(setup, capsys):
    _, _, repo, home, _ = setup
    _, out = run(setup, ["snapshot", "--date", "20261125"], capsys)
    snapshot_id = out.split()[1].rstrip(":")
    for argv in (
        ["hidden-links", "--snapshot", snapshot_id],
        ["index", "--snapshot", snapshot_id],
        ["generate", "--snapshot", snapshot_id, "--version", "v0", "--total", "20"],
        ["review", "--version", "v0"],
    ):
        run(setup, argv, capsys)
    review = home / "sets" / "v0" / "review.jsonl"
    rows = [{**json.loads(line), "verdict": "ok"} for line in review.read_text(encoding="utf-8").splitlines()]
    review.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    code, out = run(
        setup,
        ["run", "--snapshot", snapshot_id, "--version", "v0", "--mode", "local", "--run-id", "b2"],
        capsys,
    )
    result = json.loads((repo / "eval" / "results" / "b2.json").read_text(encoding="utf-8"))
    assert result["mode"] == "local" and "vs B0 (no valid B0 run yet)" in out and result["baseline"] is None
