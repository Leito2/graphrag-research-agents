import json

from ingest.__main__ import main
from ingest.wiring import Runtime
from researchcore.indexing import Indexer
from researchcore.testing import FakeClock, FakeEmbedder, FakeGraphStore, FakeVault, FakeVectorStore
from researchcore.vault import IndexPolicy

BAD = "---\nbad: [x\n---\n# Bad"
FILES = {"Hub.md": "# Hub\n[[Spoke]] [[Ghost]]", "Spoke.md": "# Spoke\nx", "Bad.md": BAD}

RUNTIMES: dict = {}                      # one fake runtime per vault path: `full` and `report` share it


def build_fake(settings):
    if settings.vault_path not in RUNTIMES:
        indexer = Indexer(FakeVault(FILES), FakeGraphStore(), FakeVectorStore(), FakeEmbedder(), FakeClock(),
                          IndexPolicy())
        RUNTIMES[settings.vault_path] = Runtime(settings=settings, indexer=indexer,
                                                vault_root=settings.vault_path, close=lambda: None)
    return RUNTIMES[settings.vault_path]


def run(argv, tmp_path, capsys, **env):
    code = main(argv, env={"VAULT_PATH": str(tmp_path / "vault"), "METRICS_PATH": str(tmp_path / "m.jsonl"),
                           **env}, build=build_fake)
    return code, capsys.readouterr()


def test_req_15_full_prints_what_was_indexed(tmp_path, capsys):
    code, out = run(["full"], tmp_path, capsys)
    assert code == 0
    assert "indexed 3" in out.out and "frontmatter errors: 1" in out.out


def test_req_17_report_lists_gaps_and_orphans_on_stdout(tmp_path, capsys):
    run(["full"], tmp_path, capsys)
    code, out = run(["report"], tmp_path, capsys)
    assert code == 0
    assert "ghost (1 link)" in out.out and "Hub.md" in out.out and "Bad.md" in out.out


def test_req_17_report_can_write_json_but_never_inside_the_vault(tmp_path, capsys):
    target = tmp_path / "out" / "report.json"
    run(["full"], tmp_path, capsys)
    code, _ = run(["report", "--json", str(target)], tmp_path, capsys)
    assert code == 0 and json.loads(target.read_text(encoding="utf-8"))["gaps"] == [
        {"target": "ghost", "count": 1}]
    inside = tmp_path / "vault" / "report.json"
    code, out = run(["report", "--json", str(inside)], tmp_path, capsys)
    assert code == 2 and "inside the vault" in out.err and not inside.exists()


def test_req_16_a_missing_vault_path_is_a_clear_error(capsys):
    code = main(["full"], env={}, build=build_fake)
    assert code == 2 and "VAULT_PATH" in capsys.readouterr().err
