"""`make demo`: index demo/vault into neo4j-test, run one ask and one research, print the resume commands.

Usage: python scripts/demo.py                          (also: make demo)
       python scripts/demo.py resume <thread_id> [--approve | --reject]

Settings: `.env.demo` over `.env`, so the gateway key stays in `.env`. The demo never touches the main index
(port 7687) or your vault (REQ-76). Checkpoints live in the Postgres schema `demo`, and approved notes are
written inside demo/vault only (REQ-75).
"""
from __future__ import annotations

import argparse
import contextlib
import os
import re
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DEMO_VAULT = ROOT / "demo" / "vault"
MAIN_NEO4J_PORT = 7687
Q_ASK = "How does hybrid search combine BM25 and dense retrieval?"
Q_RESEARCH = "Does BM25 need a GPU to be fast?"      # BM25.md claims it does: the planted contradiction

Env = Mapping[str, str]


def _endpoint(uri: str) -> tuple[str, int | None]:
    parsed = urlparse(uri)
    host = (parsed.hostname or "").lower()
    return ("localhost" if host in ("127.0.0.1", "::1") else host), parsed.port


def check_guards(demo: Env, main_env: Env) -> str | None:
    """Why the demo must not run with these settings, or None (REQ-76). Pure: nothing is touched."""
    if not (uri := demo.get("NEO4J_URI", "").strip()):
        return "NEO4J_URI is not set in .env.demo: refusing to fall back to the main index"
    if _endpoint(uri)[1] == MAIN_NEO4J_PORT:
        return f"NEO4J_URI {uri} is port {MAIN_NEO4J_PORT}, the main index: the demo uses neo4j-test (7688)"
    if (main_uri := main_env.get("NEO4J_URI", "").strip()) and _endpoint(main_uri) == _endpoint(uri):
        return f"NEO4J_URI {uri} is the same as the main index in .env"
    vault = demo.get("VAULT_PATH", "").strip()
    if not vault or (ROOT / vault).resolve() != DEMO_VAULT.resolve():
        return f"VAULT_PATH {vault!r} is not demo/vault"
    return None


def _wipe(env: Env) -> None:
    """Empty the demo Neo4j. Waits for it: `docker compose up -d` returns before the database is ready."""
    from neo4j import GraphDatabase

    with GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], env["NEO4J_PASSWORD"])) as driver:
        for attempt in range(30):
            try:
                driver.verify_connectivity()
                break
            except Exception:
                if attempt == 29:
                    raise
                time.sleep(2)
        driver.execute_query("MATCH (n) DETACH DELETE n")
        driver.execute_query("DROP INDEX chunk_embedding IF EXISTS")      # its dimension is fixed at creation


def _ensure_schema(env: Env) -> None:
    import psycopg

    with psycopg.connect(env["CHECKPOINTER_DSN"], autocommit=True) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS demo")


class _Tee:
    """Copies what is written to the real stream, so the agents' own output is not lost."""

    def __init__(self, stream, seen: list[str]) -> None:
        self._stream, self._seen = stream, seen

    def write(self, text: str) -> int:
        self._seen.append(text)
        return self._stream.write(text)

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


def _run_agents(argv: list[str], env: Env) -> tuple[int, str | None]:
    """Run `python -m agents`, showing its output as usual; also return the `thread: <id>` it prints."""
    from agents.__main__ import main as agents_main

    seen: list[str] = []
    with contextlib.redirect_stdout(_Tee(sys.stdout, seen)):
        code = agents_main(argv, env, resume_command="python scripts/demo.py resume")   # .env.demo, not .env
    found = re.search(r"^thread: (\w+)$", "".join(seen), re.MULTILINE)
    return code, found.group(1) if found else None


def _run_ingest(argv: list[str], env: Env) -> int:
    from ingest.__main__ import main as ingest_main

    return ingest_main(argv, env)


def main(
    argv: list[str] | None = None,
    env: Env | None = None,
    run_ingest: Callable[[list[str], Env], int] = _run_ingest,
    run_agents: Callable[[list[str], Env], tuple[int, str | None]] = _run_agents,
    wipe: Callable[[Env], None] = _wipe,
    ensure_schema: Callable[[Env], None] = _ensure_schema,
    demo_env_file: Path = ROOT / ".env.demo",
) -> int:
    """`env` replaces `.env` and the process environment (tests); `.env.demo` is always laid over it."""
    parser = argparse.ArgumentParser(prog="demo", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command")
    resume = commands.add_parser("resume", help="approve or reject a demo thread")
    resume.add_argument("thread_id")
    decision = resume.add_mutually_exclusive_group()
    decision.add_argument("--approve", action="store_true")
    decision.add_argument("--reject", action="store_true")
    args = parser.parse_args(argv)

    from researchadapters.dotenv import environment

    base = environment(ROOT / ".env", os.environ) if env is None else env
    demo = environment(demo_env_file, {})
    if problem := check_guards(demo, base):
        print(f"error: {problem}; nothing was changed", file=sys.stderr)
        return 2
    merged = {**base, **demo, "VAULT_PATH": str(DEMO_VAULT)}      # absolute: independent of the working dir

    if args.command == "resume":
        flag = ["--approve"] if args.approve else ["--reject"] if args.reject else []
        return run_agents(["resume", args.thread_id, *flag], merged)[0]

    wipe(merged)
    ensure_schema(merged)
    for step in (["full"], ["communities"]):
        if code := run_ingest(step, merged):
            return code
    ids: dict[str, str | None] = {}
    for command, question in (("ask", Q_ASK), ("research", Q_RESEARCH)):
        code, ids[command] = run_agents([command, question, "--no-prompt"], merged)
        if code:
            return code
    if not all(ids.values()):
        print("error: the agents did not print a thread id: nothing to resume", file=sys.stderr)
        return 1
    print("\ndemo ready; approved notes are written inside demo/vault only. Decide each note with:")
    for command, thread_id in ids.items():
        print(f"  {command}: python scripts/demo.py resume {thread_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
