"""GraphQuery over Neo4j (REQ-40, REQ-46): constant, parameterized, read-only Cypher; every query is bounded.

Only notes with a hash (indexed notes) count; folders, gaps (MissingNote) and excluded notes never appear.
PageRank uses a temporary GDS projection that is dropped right after (catalog only, not a database write).
"""

import uuid

from researchadapters.neo4j_driver import connect, raises_store_unavailable
from researchcore.indexing.model import EmbeddedChunk, Gap, NoteInfo

NEIGHBORS = (
    "UNWIND $notes AS seed "
    "OPTIONAL MATCH (:Note {path: seed})-[:LINKS_TO]-(n:Note) WHERE n.hash IS NOT NULL AND n.path <> seed "
    "WITH seed, n, COUNT { (:Note)-[:LINKS_TO]->(n) } AS incoming ORDER BY seed, incoming, n.path "
    "RETURN seed, [p IN collect(DISTINCT n.path) WHERE p IS NOT NULL][..$limit] AS paths LIMIT $limit_rows"
)
TAG_NEIGHBORS = (
    "UNWIND $notes AS seed "
    "MATCH (:Note {path: seed})-[:TAGGED]->(:Tag)<-[:TAGGED]-(n:Note) "
    "WHERE n.hash IS NOT NULL AND n.path <> seed "
    "WITH seed, n, COUNT { (:Note)-[:LINKS_TO]->(n) } AS incoming ORDER BY seed, incoming, n.path "
    "RETURN seed, collect(DISTINCT n.path)[..$limit] AS paths LIMIT $limit_rows"
)
CHUNKS = (
    "MATCH (c:Chunk) WHERE c.note_path IN $notes AND c.embedding IS NOT NULL "
    "RETURN c.id AS id, c.section_id AS section_id, c.note_path AS note_path, "
    "c.heading_path AS heading_path, c.hash AS hash, c.text AS text, c.embedding AS vector "
    "ORDER BY id LIMIT $limit"
)
BACKLINKS = (
    "MATCH (s:Note)-[:LINKS_TO|EMBEDS]->(:Note {path: $note}) WHERE s.hash IS NOT NULL AND s.path <> $note "
    "RETURN DISTINCT s.path AS path ORDER BY path LIMIT $limit"
)
SHORTEST_PATH = (
    "MATCH (a:Note {path: $source}), (b:Note {path: $target}) "
    "MATCH p = shortestPath((a)-[:LINKS_TO*..8]-(b)) "
    "WHERE all(n IN nodes(p) WHERE n:Note AND n.hash IS NOT NULL) "
    "RETURN [n IN nodes(p) | n.path] AS path LIMIT 1"
)
ORPHANS = (
    "MATCH (n:Note) WHERE n.hash IS NOT NULL "
    "AND NOT EXISTS { (o:Note)-[:LINKS_TO|EMBEDS]->(n) WHERE o <> n } "
    "RETURN n.path AS path ORDER BY path LIMIT $limit"
)
UNRESOLVED = (
    "MATCH (:Note)-[r:LINKS_TO]->(m:MissingNote) RETURN m.target AS target, count(r) AS count "
    "ORDER BY count DESC, target LIMIT $limit"
)
CENTRAL = (
    "CALL gds.graph.project($graph, 'Note', 'LINKS_TO') YIELD graphName "
    "CALL gds.pageRank.stream(graphName) YIELD nodeId, score "
    "WITH gds.util.asNode(nodeId) AS n, score WHERE n.hash IS NOT NULL "
    "RETURN n.path AS path, score ORDER BY score DESC, path LIMIT $limit"
)
BY_TAG = (
    "MATCH (n:Note)-[:TAGGED]->(t:Tag) "
    "WHERE n.hash IS NOT NULL AND (t.name = $tag OR t.name STARTS WITH $nested) "
    "RETURN DISTINCT n.path AS path ORDER BY path LIMIT $limit"
)
NOTE_INFOS = (
    "MATCH (n:Note) WHERE n.path IN $paths AND n.hash IS NOT NULL "
    "OPTIONAL MATCH (n)-[:TAGGED]->(t:Tag) "
    "RETURN n.path AS path, n.title AS title, [x IN collect(t.name) WHERE x IS NOT NULL] AS tags "
    "LIMIT $limit"
)
DROP_PROJECTION = "CALL gds.graph.drop($graph, false) YIELD graphName RETURN graphName"
READ_QUERIES = (
    NEIGHBORS,
    TAG_NEIGHBORS,
    CHUNKS,
    BACKLINKS,
    SHORTEST_PATH,
    ORPHANS,
    UNRESOLVED,
    CENTRAL,
    BY_TAG,
    NOTE_INFOS,
)
_MAX_CHUNKS = 2000


@raises_store_unavailable
class Neo4jGraphQuery:
    def __init__(
        self,
        uri: str,
        user: str,
        password: str,
        database: str | None = None,
        max_retry_seconds: float | None = None,
    ):
        self._driver = connect(uri, user, password, max_retry_seconds)
        self._db = database

    def close(self) -> None:
        self._driver.close()

    def _read(self, query: str, **params) -> list:
        return self._driver.execute_query(query, params, database_=self._db).records

    def neighbors(self, notes: list[str], per_note: int, via_tags: bool = False) -> dict[str, list[str]]:
        rows = {
            r["seed"]: list(r["paths"])
            for r in self._read(NEIGHBORS, notes=notes, limit=per_note, limit_rows=len(notes) or 1)
        }
        result = {seed: rows.get(seed, []) for seed in notes}
        if via_tags:
            for r in self._read(TAG_NEIGHBORS, notes=notes, limit=per_note, limit_rows=len(notes) or 1):
                linked = result[r["seed"]]
                linked += [p for p in r["paths"] if p not in linked][: per_note - len(linked)]
        return result

    def chunks(self, notes: list[str]) -> list[EmbeddedChunk]:
        return [
            EmbeddedChunk(
                r["id"],
                r["section_id"],
                r["note_path"],
                r["heading_path"],
                r["hash"],
                r["text"],
                tuple(r["vector"]),
            )
            for r in self._read(CHUNKS, notes=notes, limit=_MAX_CHUNKS)
        ]

    def backlinks(self, note: str, limit: int) -> list[str]:
        return [r["path"] for r in self._read(BACKLINKS, note=note, limit=limit)]

    def shortest_path(self, source: str, target: str, max_hops: int) -> list[str]:
        rows = self._read(SHORTEST_PATH, source=source, target=target)
        path = list(rows[0]["path"]) if rows else []
        return path if path and len(path) - 1 <= max_hops else []

    def orphans(self, limit: int) -> list[str]:
        return [r["path"] for r in self._read(ORPHANS, limit=limit)]

    def unresolved(self, limit: int) -> list[Gap]:
        return [Gap(r["target"], r["count"]) for r in self._read(UNRESOLVED, limit=limit)]

    def notes_by_tag(self, tag: str, limit: int) -> list[str]:
        return [r["path"] for r in self._read(BY_TAG, tag=tag, nested=tag + "/", limit=limit)]

    def note_infos(self, paths: list[str]) -> dict[str, NoteInfo]:
        rows = self._read(NOTE_INFOS, paths=paths, limit=len(paths) or 1)
        return {r["path"]: NoteInfo(r["path"], r["title"], tuple(sorted(r["tags"]))) for r in rows}

    def central(self, limit: int) -> list[tuple[str, float]]:
        graph = f"pagerank-{uuid.uuid4().hex[:12]}"
        try:
            return [(r["path"], r["score"]) for r in self._read(CENTRAL, graph=graph, limit=limit)]
        finally:
            self._read(DROP_PROJECTION, graph=graph)
