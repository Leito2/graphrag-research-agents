"""VectorStore over Neo4j's native vector index (ADR-016): vectors live on `Chunk.embedding`.

The graph adapter creates the Chunk node and its HAS_CHUNK edge; this adapter fills in the text and the vector
with the same MERGE by id, so it does not matter which store writes first (ADR-014 writes vectors first).
"""
from researchadapters.neo4j_driver import connect, raises_store_unavailable
from researchcore.indexing.model import EmbeddedChunk, Hit

INDEX_NAME = "chunk_embedding"


def vector_index_cypher() -> str:
    """The dimension is a parameter: it comes from the embedder when the collection is ensured."""
    return (f"CREATE VECTOR INDEX {INDEX_NAME} IF NOT EXISTS FOR (c:Chunk) ON (c.embedding) "
            "OPTIONS {indexConfig: {`vector.dimensions`: $dim, `vector.similarity_function`: 'cosine'}}")


@raises_store_unavailable
class Neo4jVectorStore:
    def __init__(
        self,
        uri: str,
        user: str,
        password: str,
        database: str | None = None,
        max_retry_seconds: float | None = None,
    ):
        # db.index.vector.queryNodes is deprecated for the SEARCH clause in Neo4j 2026; until the query
        # moves to SEARCH, keep the per-query deprecation notice out of the CLI output.
        self._driver = connect(
            uri, user, password, max_retry_seconds, notifications_disabled_classifications=["DEPRECATION"]
        )
        self._db = database

    def close(self) -> None:
        self._driver.close()

    def ensure_collection(self, dim: int) -> None:
        self._driver.execute_query(vector_index_cypher(), {"dim": dim}, database_=self._db)
        existing = self._driver.execute_query(
            "SHOW VECTOR INDEXES YIELD name, options WHERE name = $name RETURN options",
            {"name": INDEX_NAME}, database_=self._db).records
        configured = existing[0]["options"]["indexConfig"]["vector.dimensions"] if existing else dim
        if configured != dim:
            raise ValueError(f"vector index {INDEX_NAME} has {configured} dimensions, the embedder has {dim}")
        # delete-by-note runs on every write: without this index it scans every chunk
        self._driver.execute_query(
            "CREATE INDEX chunk_note_path IF NOT EXISTS FOR (c:Chunk) ON (c.note_path)", database_=self._db)
        self._driver.execute_query("CALL db.awaitIndexes(300)", database_=self._db)

    def upsert(self, chunks: list[EmbeddedChunk]) -> None:
        rows = [{"id": c.id, "section_id": c.section_id, "note_path": c.note_path,
                 "heading_path": c.heading_path, "hash": c.hash, "text": c.text, "vector": list(c.vector)}
                for c in chunks]
        if rows:
            self._driver.execute_query(
                "UNWIND $rows AS r MERGE (c:Chunk {id: r.id}) SET c.section_id = r.section_id, "
                "c.note_path = r.note_path, c.heading_path = r.heading_path, c.hash = r.hash, "
                "c.text = r.text, c.embedding = r.vector", {"rows": rows}, database_=self._db)

    def delete_note(self, path: str, except_hash: str | None = None) -> None:
        self._driver.execute_query(
            "MATCH (c:Chunk {note_path: $path}) WHERE $except IS NULL OR c.hash <> $except DETACH DELETE c",
            {"path": path, "except": except_hash}, database_=self._db)

    def search(self, vector: list[float], k: int) -> list[Hit]:
        records = self._driver.execute_query(
            f"CALL db.index.vector.queryNodes('{INDEX_NAME}', $k, $vector) YIELD node, score "
            "RETURN node.id AS id, node.note_path AS note_path, node.heading_path AS heading_path, "
            "node.text AS text, score ORDER BY score DESC, id", {"k": k, "vector": list(vector)},
            database_=self._db).records
        return [Hit(r["id"], r["note_path"], r["heading_path"], r["text"], r["score"]) for r in records]
