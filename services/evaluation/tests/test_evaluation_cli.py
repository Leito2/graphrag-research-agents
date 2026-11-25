import json

import pytest

from evaluation.__main__ import main
from evaluation.wiring import EvalRuntime
from researchadapters.fs_snapshot import FsSnapshotter
from researchcore.indexing import Indexer
from researchcore.testing import FakeClock, FakeEmbedder, FakeGraphStore, FakeVault, FakeVectorStore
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
    graph = FakeGraphStore()

    def build(settings):
        snap = FsSnapshotter(settings.eval_home, repo / "eval" / "snapshot", forbidden=[repo, vault_dir])

        def eval_indexer(folder):
            from researchadapters.fs_vault import FsVault

            return Indexer(
                FsVault(folder), graph, FakeVectorStore(), FakeEmbedder(), FakeClock(), IndexPolicy()
            )

        return EvalRuntime(settings, FakeVault(files), snap, eval_indexer, close=lambda: None)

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
