"""CommunityStore over Neo4j + GDS Leiden (REQ-42, ADR-023, ADR-025).

Leiden runs on a temporary projection of indexed notes and undirected note-to-note LINKS_TO (folders and gaps
are not projected), with a fixed seed and one thread so the partition is reproducible. Notes without links are
left out. Summaries move to the new communities only when the members and their contents are unchanged.
"""

import uuid

from researchadapters.neo4j_driver import connect, raises_store_unavailable
from researchcore.communities import Community, fingerprint, members_hash

PROJECT = (
    "MATCH (s:Note)-[:LINKS_TO]->(t:Note) WHERE s.hash IS NOT NULL AND t.hash IS NOT NULL AND s <> t "
    "WITH gds.graph.project($graph, s, t, {}, {undirectedRelationshipTypes: ['*']}) AS g RETURN g.graphName"
)
LEIDEN = (
    "CALL gds.leiden.stream($graph, {randomSeed: $seed, concurrency: 1}) YIELD nodeId, communityId "
    "WITH gds.util.asNode(nodeId) AS n, communityId RETURN n.path AS path, n.hash AS hash, communityId"
)
DROP = "CALL gds.graph.drop($graph, false) YIELD graphName RETURN graphName"


@raises_store_unavailable
class Neo4jCommunityStore:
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

    def _run(self, query: str, **params) -> list:
        return self._driver.execute_query(query, params, database_=self._db).records

    def available(self) -> bool:
        try:
            self._run("RETURN gds.version() AS version")
        except Exception:  # noqa: BLE001 - any failure means GDS is missing
            return False
        return True

    def fingerprint(self) -> str:
        rows = self._run("MATCH (n:Note) WHERE n.hash IS NOT NULL RETURN n.path AS path, n.hash AS hash")
        return fingerprint({r["path"]: r["hash"] for r in rows})

    def computed_fingerprint(self) -> str | None:
        rows = self._run("MATCH (r:CommunityRun) RETURN r.fingerprint AS fingerprint LIMIT 1")
        return rows[0]["fingerprint"] if rows else None

    def compute(self, seed: int = 42) -> str:
        current = self.fingerprint()
        previous = {
            r["members_hash"]: r
            for r in self._run(
                "MATCH (c:Community) WHERE c.summary IS NOT NULL AND c.summary_hash = c.members_hash "
                "RETURN c.members_hash AS members_hash, c.summary AS summary, c.vector AS vector"
            )
        }
        graph = f"communities-{uuid.uuid4().hex[:12]}"
        groups: dict[int, dict[str, str]] = {}
        try:
            self._run(PROJECT, graph=graph)
            for r in self._run(LEIDEN, graph=graph, seed=seed):
                groups.setdefault(r["communityId"], {})[r["path"]] = r["hash"]
        finally:
            self._run(DROP, graph=graph)
        ordered = sorted((tuple(sorted(m)), m) for m in groups.values() if len(m) >= 2)
        rows = []
        for i, (members, hashes) in enumerate(ordered):
            digest = members_hash(hashes)
            old = previous.get(digest)
            rows.append(
                {
                    "id": f"c{i}",
                    "members": list(members),
                    "members_hash": digest,
                    "summary": old["summary"] if old else None,
                    "vector": old["vector"] if old else None,
                }
            )
        with self._driver.session(database=self._db) as session:
            session.execute_write(self._replace, rows, current, seed)
        return current

    @staticmethod
    def _replace(tx, rows: list[dict], current: str, seed: int) -> None:
        tx.run("MATCH (c:Community) DETACH DELETE c")
        tx.run("MATCH (n:Note) WHERE n.community IS NOT NULL REMOVE n.community")
        tx.run(
            "UNWIND $rows AS r CREATE (c:Community {id: r.id, members_hash: r.members_hash}) "
            "SET c.summary = r.summary, c.vector = r.vector, "
            "c.summary_hash = CASE WHEN r.summary IS NULL THEN null ELSE r.members_hash END "
            "WITH c, r UNWIND r.members AS path MATCH (n:Note {path: path}) "
            "SET n.community = r.id CREATE (n)-[:IN_COMMUNITY]->(c)",
            rows=rows,
        )
        tx.run(
            "MERGE (r:CommunityRun {id: 'current'}) SET r.fingerprint = $fp, r.seed = $seed",
            fp=current,
            seed=seed,
        )

    def communities(self) -> list[Community]:
        rows = self._run(
            "MATCH (c:Community) OPTIONAL MATCH (n:Note)-[:IN_COMMUNITY]->(c) "
            "WITH c, collect(n.path) AS members RETURN c.id AS id, members, c.members_hash AS members_hash, "
            "c.summary AS summary, c.summary_hash AS summary_hash, c.vector AS vector ORDER BY id"
        )
        return [
            Community(
                r["id"],
                tuple(sorted(r["members"])),
                r["members_hash"],
                r["summary"],
                r["summary_hash"],
                tuple(r["vector"]) if r["vector"] is not None else None,
            )
            for r in rows
        ]

    def save_summary(self, community_id: str, summary: str, members_hash: str, vector: list[float]) -> None:
        self._run(
            "MATCH (c:Community {id: $id}) "
            "SET c.summary = $summary, c.summary_hash = $hash, c.vector = $vector",
            id=community_id,
            summary=summary,
            hash=members_hash,
            vector=list(vector),
        )
