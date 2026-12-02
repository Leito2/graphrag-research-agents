"""Fixtures shared by the integration tests: the P0 gateway mock, run as a process tree and killed whole."""

import hashlib
import os
import secrets
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

import httpx
import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
P0 = Path(os.environ.get("LLM_GATEWAY_DIR", REPO.parent / "llm-gateway"))


def kill_tree(process: subprocess.Popen) -> None:
    """Stop `process` and its children: `terminate` leaves the uvicorn grandchild of `uv run` alive."""
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)  # started with start_new_session
    process.wait(timeout=20)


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
        if provider.get("kind") == "ollama":
            provider["base_url"] = "http://127.0.0.1:9/v1"  # closed port: a running Ollama is never reached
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
        start_new_session=os.name != "nt",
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
        kill_tree(process)
