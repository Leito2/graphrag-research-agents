"""Shared fixtures for the tests that need the Docker services (`pytest -m integration`)."""
import os

import pytest


@pytest.fixture
def neo4j_conn():
    """Connection settings of the throwaway test Neo4j, emptied (nodes and the vector index) for each test.

    The index is dropped because its dimension is fixed when it is created, and each test picks its own
    embedder.
    """
    from neo4j import GraphDatabase

    uri = os.environ.get("NEO4J_TEST_URI", "bolt://localhost:7688")    # docker compose --profile test up -d
    if uri.endswith(":7687"):
        pytest.fail("refusing to empty the Neo4j on port 7687: it holds your real index. Use the test "
                    "database on port 7688 (docker compose --profile test up -d neo4j-test)")
    user = os.environ.get("NEO4J_TEST_USER", "neo4j")
    password = os.environ.get("NEO4J_TEST_PASSWORD", "research-dev-only")
    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        driver.execute_query("MATCH (n) DETACH DELETE n")
        driver.execute_query("DROP INDEX chunk_embedding IF EXISTS")
    return uri, user, password
