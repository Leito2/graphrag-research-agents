"""REQ-02: a saved note is retrievable within 10 seconds, measured with the real watcher, Neo4j and e5."""
import threading
import time

import pytest

from ingest.watcher import VaultWatcher
from ingest.wiring import SystemClock
from researchadapters.e5_embedder import E5Embedder
from researchadapters.fs_vault import FsVault
from researchadapters.neo4j_graph import Neo4jGraphStore
from researchadapters.neo4j_vectors import Neo4jVectorStore
from researchcore.indexing import Indexer
from researchcore.vault import IndexPolicy

pytestmark = pytest.mark.integration

BUDGET_SECONDS = 10.0


def test_req_02_saved_note_retrievable_within_10s(tmp_path, neo4j_conn, capsys):
    (tmp_path / "Area").mkdir()
    existing = tmp_path / "Area" / "Existing.md"
    existing.write_text("# Existing\nA note that was already indexed.", encoding="utf-8")
    graph, vectors, embedder = Neo4jGraphStore(*neo4j_conn), Neo4jVectorStore(*neo4j_conn), E5Embedder()
    indexer = Indexer(FsVault(tmp_path), graph, vectors, embedder, SystemClock(), IndexPolicy())
    indexer.full_index()
    embedder.embed_query("warm up the model")                      # the budget is for a running service

    committed = []
    def record(event, report):
        committed.extend(report.freshness)

    watcher = VaultWatcher(tmp_path, indexer, on_report=record)
    stop = threading.Event()
    thread = threading.Thread(target=watcher.run, args=(stop,), daemon=True)
    thread.start()
    time.sleep(1.0)                                                # let the observer attach
    try:
        saved_at = time.time()
        (tmp_path / "Area" / "Fresh.md").write_text(
            "# Fresh\nThe zorblax protocol negotiates tokens between the two agents.", encoding="utf-8")
        found_at = None
        while time.time() - saved_at < BUDGET_SECONDS + 5:
            hits = vectors.search(embedder.embed_query("zorblax protocol negotiation"), 1)
            if hits and hits[0].note_path == "Area/Fresh.md":
                found_at = time.time()
                break
            time.sleep(0.2)
        assert found_at is not None, "the saved note never became retrievable"
        elapsed = found_at - saved_at
        with capsys.disabled():
            print(f"\nsaved note retrievable after {elapsed:.2f}s (budget {BUDGET_SECONDS:.0f}s)")
        assert elapsed < BUDGET_SECONDS
        for _ in range(50):                      # vectors are written first (ADR-014); the report comes after
            if committed:
                break
            time.sleep(0.1)
        assert committed and committed[0].path == "Area/Fresh.md" and committed[0].seconds < BUDGET_SECONDS
    finally:
        stop.set()
        thread.join(timeout=5)
        graph.close()
        vectors.close()
