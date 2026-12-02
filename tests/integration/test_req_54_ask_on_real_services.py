"""GRA-004 on the real services: Postgres checkpointer, neo4j-test, e5 and the P0 gateway mock.

The mock cannot produce the JSON the answerer needs (the gateway answers 502 invalid_structured_output), so a
run through it always reaches the approval gate with "insufficient evidence": that is what the CLI tests
assert. The planted stale and unsupported claims (REQ-49) run at the `ResearchAgent` level with real Neo4j
adapters and a scripted model.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agents.__main__ import main
from agents.graph import ResearchAgent
from agents.wiring import build_agent
from ingest.wiring import SystemClock
from researchadapters.e5_embedder import E5Embedder
from researchadapters.fs_vault import FsVault
from researchadapters.fs_writer import FsNoteWriter
from researchadapters.neo4j_graph import Neo4jGraphStore
from researchadapters.neo4j_query import Neo4jGraphQuery
from researchadapters.neo4j_vectors import Neo4jVectorStore
from researchcore.answering import Answerer
from researchcore.indexing import Indexer
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.research.ask import AskSteps
from researchcore.research.audit import FactAuditor
from researchcore.retrieval import LocalRetriever
from researchcore.testing import FakeClock, ScriptedLLM
from researchcore.vault import IndexPolicy

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[2]
DSN = os.environ.get("CHECKPOINTER_TEST_DSN", "postgresql://research:research@localhost:5432/research")
OUTPUT = "Research Out"
QUESTION = "What is Neo4j?"
OK, BAD, FRESH = "Neo4j is a graph database.", "Neo4j is a SQL database.", "Neo4j has a vector index."
SUPPORTED = json.dumps({"supported": True, "reason": "the text says so"})
UNSUPPORTED = json.dumps({"supported": False, "reason": "not in the text"})
_OWN_ENV = ("VAULT_", "NEO4J_", "LLM_", "CHECKPOINTER_", "RESEARCH_", "ASK_", "EMBEDDING_", "ANSWER_")


def answer(*claims):
    return json.dumps(
        {"insufficient_evidence": not claims, "claims": [{"text": t, "citations": [1]} for t in claims]}
    )


@pytest.fixture(scope="module")
def embedder():
    return E5Embedder()


def index(vault, conn, embedder):
    graph, vectors = Neo4jGraphStore(*conn), Neo4jVectorStore(*conn)
    try:
        Indexer(FsVault(vault), graph, vectors, embedder, SystemClock(), IndexPolicy()).full_index()
    finally:
        graph.close()
        vectors.close()


@pytest.fixture
def vault(tmp_path, neo4j_conn, embedder):
    """A copy of the fixture vault, indexed into the test Neo4j."""
    path = tmp_path / "vault"
    shutil.copytree(REPO / "eval" / "fixtures" / "vault", path)
    index(path, neo4j_conn, embedder)
    return path


def settings_env(vault, conn, gateway):
    url, key = gateway
    return {
        "VAULT_PATH": str(vault),
        "RESEARCH_OUTPUT_DIR": OUTPUT,
        "NEO4J_URI": conn[0],
        "NEO4J_USER": conn[1],
        "NEO4J_PASSWORD": conn[2],
        "LLM_GATEWAY_URL": url,
        "LLM_GATEWAY_KEY": key,
        "LLM_GATEWAY_RETRY_DELAYS": "",  # the mock never answers JSON: do not wait 210 s per call
        "VAULT_CLOUD_CONSENT": "true",
        "CHECKPOINTER_DSN": DSN,
    }


def run_agents(tmp_path, env, *argv):
    """`python -m agents ...` in its own process, from an empty folder so no .env is read."""
    work = tmp_path / "cwd"
    work.mkdir(exist_ok=True)
    base = {k: v for k, v in os.environ.items() if not k.startswith(_OWN_ENV)}
    done = subprocess.run(
        [sys.executable, "-m", "agents", *argv],
        cwd=work, env={**base, **env}, capture_output=True, text=True, timeout=600, check=False,
    )  # fmt: skip
    return done.returncode, done.stdout, done.stderr


def test_req_54_thread_resumes_in_a_second_process_and_the_note_is_written_once(
    tmp_path, vault, neo4j_conn, gateway
):
    env = settings_env(vault, neo4j_conn, gateway)
    out_dir = vault / OUTPUT

    code, out, err = run_agents(tmp_path, env, "ask", QUESTION, "--no-prompt")

    assert code == 0, err
    thread_id = re.match(r"thread: (\w+)", out).group(1)
    assert "insufficient evidence" in out  # the mock cannot produce a cited claim
    assert "waiting for approval" in out  # a 502 from the mock is not a degraded completion: no record
    assert not out_dir.exists()  # nothing is written before the decision
    code, out, err = run_agents(tmp_path, env, "pending")
    assert code == 0 and thread_id in out, err

    code, out, err = run_agents(tmp_path, env, "resume", thread_id, "--approve")  # a new process

    assert code == 0, err
    written = re.search(r"written: (.+)", out).group(1)
    assert written.startswith(f"{OUTPUT}/") and (vault / written).is_file()
    assert "insufficient evidence" in (vault / written).read_text(encoding="utf-8")
    code, out, err = run_agents(tmp_path, env, "resume", thread_id, "--approve")  # a third one: no rewrite
    assert code == 0 and "already" in out, err
    assert len(list(out_dir.iterdir())) == 1
    assert thread_id not in run_agents(tmp_path, env, "pending")[1]


def snapshot(root, skip):
    return {
        str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if p.is_file() and skip not in p.relative_to(root).parts
    }


def test_req_12_a_full_ask_and_approve_leaves_every_file_outside_the_output_folder_untouched(
    vault, neo4j_conn, gateway
):
    before = snapshot(vault, OUTPUT)
    env = settings_env(vault, neo4j_conn, gateway)

    code = main(["ask", QUESTION], env, lambda s: build_agent(s, InMemorySaver()), lambda _: "y")

    assert code == 0
    assert len(list((vault / OUTPUT).iterdir())) == 1  # the one approved note
    assert snapshot(vault, OUTPUT) == before


class EditAfterDraft(ScriptedLLM):
    """Right after the draft call, edits the note cited as [1] and re-indexes: the citation goes stale."""

    def __init__(self, *replies, vault, conn, embedder):
        super().__init__(*replies)
        self._vault, self._conn, self._embedder = vault, conn, embedder

    def complete(self, alias, messages, **kwargs):
        done = super().complete(alias, messages, **kwargs)
        if len(self.calls) == 1:
            prompt = "\n".join(str(m["content"]) for m in messages)
            path = self._vault / re.search(r"\[1\] \(([^)#]+)#", prompt).group(1)
            path.write_text(path.read_text(encoding="utf-8") + "\n\nEdited.\n", encoding="utf-8")
            index(self._vault, self._conn, self._embedder)
        return done


def run_planted(vault, conn, embedder, llm, max_iterations):
    """The `ask` loop on the real Neo4j adapters and e5, with a scripted model; returns the proposed note."""
    vectors, query = Neo4jVectorStore(*conn), Neo4jGraphQuery(*conn)
    gateway = VaultAwareLLM(llm, CloudPolicy(consent=True))
    steps = AskSteps(
        LocalRetriever(vectors, embedder, query),
        Answerer(gateway, "smart"),
        FactAuditor(query, gateway, "judge"),
        FakeClock(1_800_000_000.0),
        llm=gateway,
    )
    try:
        return (
            ResearchAgent(steps, FsNoteWriter(vault, OUTPUT), InMemorySaver(), OUTPUT)
            .start(QUESTION, retrieval_mode="local", max_iterations=max_iterations)
            .note
        )
    finally:
        vectors.close()
        query.close()


def test_req_49_stale_citation_is_found_in_the_real_index_and_redrafted_without_a_judge_call(
    vault, neo4j_conn, embedder
):
    llm = EditAfterDraft(
        answer(OK), answer(FRESH), SUPPORTED, vault=vault, conn=neo4j_conn, embedder=embedder
    )

    note = run_planted(vault, neo4j_conn, embedder, llm, max_iterations=1)

    assert len(llm.calls) == 3  # draft, redraft, one judge call: the stale claim was never judged
    assert f"{FRESH} [[" in note and OK not in note
    assert "Removed claims" not in note


def test_req_49_stale_citation_is_removed_when_no_iteration_is_left(vault, neo4j_conn, embedder):
    llm = EditAfterDraft(answer(OK), vault=vault, conn=neo4j_conn, embedder=embedder)

    note = run_planted(vault, neo4j_conn, embedder, llm, max_iterations=0)

    assert len(llm.calls) == 1  # no judge call for a stale claim
    assert f"## Removed claims\n\n- {OK} — stale" in note
    assert "insufficient evidence" in note and "confidence: degraded" in note


def test_req_49_unsupported_claim_is_removed_after_max_iterations(vault, neo4j_conn, embedder):
    llm = ScriptedLLM(answer(OK, BAD), SUPPORTED, UNSUPPORTED, answer(OK, BAD), SUPPORTED, UNSUPPORTED)

    note = run_planted(vault, neo4j_conn, embedder, llm, max_iterations=1)

    assert len(llm.calls) == 6
    assert f"{OK} [[" in note.split("## Removed claims")[0]
    assert f"## Removed claims\n\n- {BAD} — unsupported" in note
    assert "confidence: degraded" in note
