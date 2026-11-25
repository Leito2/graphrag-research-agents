"""Shared fixtures for the tests that need the Docker services (`pytest -m integration`)."""
import os

import pytest


@pytest.fixture
def neo4j_conn():
    """Connection settings of the local Neo4j, with the database emptied (nodes and the vector index).

    The index is dropped because its dimension is fixed when it is created, and each test picks its own
    embedder.
    """
    from neo4j import GraphDatabase

    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    user = os.environ.get("NEO4J_USER", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD", "research-dev-only")
    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        driver.execute_query("MATCH (n) DETACH DELETE n")
        driver.execute_query("DROP INDEX chunk_embedding IF EXISTS")
    return uri, user, password
