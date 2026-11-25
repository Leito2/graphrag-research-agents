"""REQ-38: the whole evaluation pipeline runs on a fixture vault against the gateway's mock, offline.

P0 (`llm-gateway`, found at LLM_GATEWAY_DIR or ../llm-gateway) is started with GW_ENV=test from a temporary
folder, so it reads no .env, registers no real provider and only the mock answers. The run must finish and
must be marked invalid: the mock is a degraded link and cannot produce the JSON the answers need (REQ-36).
"""

import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path

import httpx
import pytest
import yaml

from evaluation.__main__ import main
from researchadapters.fs_sets import FsSets
from researchcore.eval.questions import Question

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[2]
P0 = Path(os.environ.get("LLM_GATEWAY_DIR", REPO.parent / "llm-gateway"))


@pytest.fixture
def gateway(tmp_path):
    if not (P0 / "config" / "routes.yaml").exists():
        pytest.skip(f"llm-gateway not found at {P0}; set LLM_GATEWAY_DIR")
    key = "gw_agents-p4_" + secrets.token_hex(16)
    work = tmp_path / "gw"
    work.mkdir()
    clients = {
        "clients": {
            "agents-p4": {
                "key_sha256": hashlib.sha256(key.encode()).hexdigest(),
                "rpm": 100000,
                "allowed_aliases": ["fast", "smart", "judge"],
            }
        }
    }
    (work / "clients.yaml").write_text(yaml.safe_dump(clients), encoding="utf-8")
    providers = yaml.safe_load((P0 / "config" / "providers.yaml").read_text(encoding="utf-8"))
    for provider in providers["providers"].values():
        if "api_key_env" in provider:
            provider["api_key_env"] = "GW_TEST_NEVER_SET"  # no real provider can register
    (work / "providers.yaml").write_text(yaml.safe_dump(providers), encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GW_")}
    env.update(
        GW_ENV="test",
        GW_CLIENTS_FILE=str(work / "clients.yaml"),
        GW_PROVIDERS_FILE=str(work / "providers.yaml"),
        GW_ROUTES_FILE=str(P0 / "config" / "routes.yaml"),
        GW_CACHE_BACKEND="off",
        GW_EMBEDDER="off",
    )
    process = subprocess.Popen(
        [
            shutil.which("uv"),
            "run",
            "--project",
            str(P0),
            "uvicorn",
            "llm_gateway.main:app",
            "--port",
            str(port),
        ],
        cwd=work,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{url}/healthz", timeout=1).status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.5)
        else:
            pytest.fail("llm-gateway did not start")
        yield f"{url}/v1", key
    finally:
        process.terminate()
        process.wait(timeout=20)


def test_req_38_pipeline_runs_against_the_gateway_mock(tmp_path, gateway, neo4j_conn, capsys):
    url, key = gateway
    repo, home = tmp_path / "repo", tmp_path / "home"
    repo.mkdir()
    env = {
        "VAULT_PATH": str(REPO / "eval" / "fixtures" / "vault"),
        "EVAL_HOME": str(home),
        "EVAL_NEO4J_URI": neo4j_conn[0],
        "NEO4J_USER": neo4j_conn[1],
        "NEO4J_PASSWORD": neo4j_conn[2],
        "LLM_GATEWAY_URL": url,
        "LLM_GATEWAY_KEY": key,
        "VAULT_CLOUD_CONSENT": "true",
    }

    def cli(*argv: str) -> tuple[int, str]:
        code = main(list(argv), env=env, repo_root=repo)
        return code, capsys.readouterr().out

    code, out = cli("snapshot", "--date", "20261125")
    snapshot_id = out.split()[1].rstrip(":")
    assert code == 0 and "15 notes" in out
    assert cli("hidden-links", "--snapshot", snapshot_id)[0] == 0
    assert cli("index", "--snapshot", snapshot_id)[0] == 0

    lines = (REPO / "eval" / "fixtures" / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    questions = [Question(**{**row, "sources": tuple(row["sources"])}) for row in map(json.loads, lines)]
    FsSets(home, repo / "eval" / "sets").save("fixture", questions, snapshot_id, seed=1)
    cli("review", "--version", "fixture")
    review = home / "sets" / "fixture" / "review.jsonl"
    rows = [{**json.loads(line), "verdict": "ok"} for line in review.read_text(encoding="utf-8").splitlines()]
    review.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert cli("review", "--version", "fixture")[0] == 0

    code, out = cli("run", "--snapshot", snapshot_id, "--version", "fixture", "--run-id", "ci")
    result = json.loads((repo / "eval" / "results" / "ci.json").read_text(encoding="utf-8"))
    assert code == 1 and "INVALID" in out  # the mock is degraded: never a result
    reason = result["invalid_reason"]  # the mock replies degraded text, or no valid JSON at all
    assert result["valid"] is False and ("degraded" in reason or "structured output" in reason)
    assert result["questions"] == 11 and result["recall_at_10"] is not None  # every stage ran to the end
    assert (home / "runs" / "ci" / "answers.jsonl").exists()

    code, out = cli(
        "run", "--snapshot", snapshot_id, "--version", "fixture", "--mode", "local", "--run-id", "ci-b2"
    )
    local = json.loads((repo / "eval" / "results" / "ci-b2.json").read_text(encoding="utf-8"))
    assert code == 1 and local["mode"] == "local" and local["questions"] == 11
    assert local["baseline"] is None  # the B0 run above is invalid: nothing to compare
