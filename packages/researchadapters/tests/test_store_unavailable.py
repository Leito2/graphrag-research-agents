"""A Neo4j or embedder outage surfaces as the port error `StoreUnavailable`, not a driver error (REQ-73)."""

import socket

import pytest
from neo4j.exceptions import ServiceUnavailable, SessionExpired

from researchadapters.e5_embedder import E5Embedder
from researchadapters.neo4j_communities import Neo4jCommunityStore
from researchadapters.neo4j_query import Neo4jGraphQuery
from researchadapters.neo4j_vectors import Neo4jVectorStore
from researchcore.ports import StoreUnavailable


def _closed_port() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"bolt://127.0.0.1:{s.getsockname()[1]}"


CLOSED_PORT = _closed_port()
CALLS = {
    Neo4jGraphQuery: lambda s: s.notes_by_tag("ml", 5),
    Neo4jVectorStore: lambda s: s.search([0.0, 1.0], 3),
    Neo4jCommunityStore: lambda s: s.communities(),
}


def test_req_73_nothing_listening_raises_store_unavailable_and_does_not_retry_for_30_seconds():
    store = Neo4jGraphQuery(CLOSED_PORT, "neo4j", "x", max_retry_seconds=0.1)
    with pytest.raises(StoreUnavailable) as raised:
        store.notes_by_tag("ml", 5)
    assert raised.value.service == "neo4j"
    assert isinstance(raised.value.__cause__, ServiceUnavailable)
    store.close()


class DeadDriver:
    def __init__(self, error):
        self._error = error

    def execute_query(self, *args, **kwargs):
        raise self._error

    def session(self, *args, **kwargs):
        raise self._error

    def close(self):
        pass


@pytest.mark.parametrize("adapter", CALLS)
@pytest.mark.parametrize("error", [ServiceUnavailable("down"), SessionExpired("gone")])
def test_req_73_every_neo4j_adapter_turns_a_lost_connection_into_store_unavailable(adapter, error):
    store = adapter(CLOSED_PORT, "neo4j", "x")
    store._driver = DeadDriver(error)
    with pytest.raises(StoreUnavailable, match="neo4j") as raised:
        CALLS[adapter](store)
    assert raised.value.service == "neo4j" and raised.value.__cause__ is error


def test_req_73_other_driver_errors_are_not_disguised_as_an_outage():
    store = Neo4jGraphQuery(CLOSED_PORT, "neo4j", "x")
    store._driver = DeadDriver(ValueError("bad query"))
    with pytest.raises(ValueError, match="bad query"):
        store.orphans(3)


def test_req_73_embedder_whose_model_cannot_load_raises_store_unavailable(monkeypatch):
    import fastembed

    def refuse(*args, **kwargs):
        raise ValueError("model not found")

    monkeypatch.setattr(fastembed.TextEmbedding, "__init__", refuse)
    embedder = E5Embedder(model_name="no-such-model-for-this-test")
    with pytest.raises(StoreUnavailable) as raised:
        embedder.embed_query("anything")
    assert raised.value.service == "embedder"
    assert isinstance(raised.value.__cause__, ValueError)
