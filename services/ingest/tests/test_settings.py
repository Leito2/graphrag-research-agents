import json
from pathlib import Path

import pytest

from ingest.metrics import append_freshness, read_freshness_seconds
from ingest.settings import Settings
from researchcore.indexing import Freshness


def test_req_16_settings_come_from_the_environment_with_safe_defaults():
    s = Settings.from_env({"VAULT_PATH": "C:/vault"})
    assert s.vault_path == Path("C:/vault")
    assert s.exclude_folders == (".obsidian",) and s.private_tag == "private"
    assert s.index_research_output is False and s.observer == "native"
    assert s.embedding_model == "intfloat/multilingual-e5-small"
    policy = s.policy()
    assert policy.is_indexable("A/Note.md", ["ml"]) and not policy.is_indexable("A/Note.md", ["private"])


def test_req_16_exclusions_private_tag_and_output_folder_are_configurable():
    s = Settings.from_env({"VAULT_PATH": "/v", "VAULT_EXCLUDE": ".obsidian, _private ,Drafts",
                           "PRIVATE_TAG": "secret", "RESEARCH_OUTPUT_DIR": "99 - Research Agent",
                           "INDEX_RESEARCH_OUTPUT": "true", "INGEST_OBSERVER": "polling"})
    assert s.exclude_folders == (".obsidian", "_private", "Drafts")
    assert s.observer == "polling" and s.index_research_output is True
    policy = s.policy()
    assert not policy.is_indexable("_private/N.md") and not policy.is_indexable("A/N.md", ["secret/x"])
    assert policy.is_indexable("99 - Research Agent/Out.md")              # indexing the output is opt-in


def test_the_research_output_folder_is_not_indexed_by_default():
    s = Settings.from_env({"VAULT_PATH": "/v", "RESEARCH_OUTPUT_DIR": "99 - Research Agent"})
    assert not s.policy().is_indexable("99 - Research Agent/Out.md")


def test_missing_vault_path_and_bad_observer_are_rejected():
    with pytest.raises(ValueError, match="VAULT_PATH"):
        Settings.from_env({})
    with pytest.raises(ValueError, match="INGEST_OBSERVER"):
        Settings.from_env({"VAULT_PATH": "/v", "INGEST_OBSERVER": "magic"})


def test_req_20_freshness_is_appended_as_json_lines_without_note_content(tmp_path):
    log = tmp_path / "mlruns" / "metrics.jsonl"
    append_freshness(log, [Freshness("A.md", 10.0, 11.5, 1.5), Freshness("B.md", 20.0, 22.0, 2.0)])
    append_freshness(log, [Freshness("C.md", 30.0, 33.0, 3.0)])
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert rows[0] == {"metric": "index_freshness_seconds", "path": "A.md", "mtime": 10.0,
                       "committed_at": 11.5, "seconds": 1.5}
    assert read_freshness_seconds(log) == [1.5, 2.0, 3.0]
    assert read_freshness_seconds(tmp_path / "missing.jsonl") == []
