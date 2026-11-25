"""Neo4j adapter (ADR-006): the domain schema, the GraphStore port and the Text2Cypher write guard."""
from neo4j import GraphDatabase, ManagedTransaction

from researchcore.graph.schema import NODE_KEYS
from researchcore.indexing.model import Gap, NoteGraph, ResolvedLink, vector_id
from researchcore.vault.resolver import note_key

WRITE_CLAUSES = ("CREATE", "MERGE", "DELETE", "DETACH", "SET", "REMOVE", "DROP", "LOAD CSV", "CALL DBMS")
_FOLDER_GC_ROUNDS = 12                    # deepest folder tree the cleanup can unwind in one transaction


def constraints_cypher() -> list[str]:
    return [
        f"CREATE CONSTRAINT {label.lower()}_{key} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
        for label, key in NODE_KEYS.items()
    ]


def is_read_only(cypher: str) -> bool:
    """First guard for Text2Cypher (PLAN §4.3); the read-only DB role is the second one."""
    upper = " ".join(cypher.upper().split())
    return not any(clause in upper for clause in WRITE_CLAUSES) and " LIMIT " in f" {upper} "


def _link_rows(links: list[ResolvedLink], kind: str, embed: bool | None = None) -> list[dict]:
    return [{"target": link.target, "alias": link.alias, "heading": link.heading,
             "target_key": link.target_key, "target_name": link.target_name, "embed": link.embed}
            for link in links if link.kind == kind and (embed is None or link.embed == embed)]


_LINK_EDGES = (            # (kind, embed filter, node label, relationship type)
    ("note", False, "Note", "LINKS_TO"), ("note", True, "Note", "EMBEDS"),
    ("folder", None, "Folder", "LINKS_TO"), ("attachment", None, "Attachment", "EMBEDS"),
    ("missing", None, "MissingNote", "LINKS_TO"),
)
_TARGET_KEY = {"Note": "path", "Folder": "path", "Attachment": "path", "MissingNote": "target"}


def _write_links(tx: ManagedTransaction, path: str, links: list[ResolvedLink]) -> None:
    """Replace the outgoing links of a note. Links to excluded notes are kept as properties: there is no node
    to point to, but the indexer must find this note again if the target stops being excluded."""
    tx.run("MATCH (n:Note {path: $path})-[r:LINKS_TO|EMBEDS]->() DELETE r", path=path)
    excluded = [link for link in links if link.kind == "excluded"]
    tx.run("MATCH (n:Note {path: $path}) SET n.excluded_keys = $keys, n.excluded_names = $names", path=path,
           keys=sorted({link.target_key for link in excluded}),
           names=sorted({link.target_name for link in excluded}))
    for kind, embed, label, rel in _LINK_EDGES:
        if rows := _link_rows(links, kind, embed):
            tx.run(
                f"MATCH (n:Note {{path: $path}}) UNWIND $rows AS r "
                f"MERGE (t:{label} {{{_TARGET_KEY[label]}: r.target}}) "
                f"CREATE (n)-[:{rel} {{alias: r.alias, heading: r.heading, target_key: r.target_key, "
                f"target_name: r.target_name, embed: r.embed}}]->(t)", path=path, rows=rows)


def _collect_garbage(tx: ManagedTransaction) -> None:
    tx.run("MATCH (m:MissingNote) WHERE NOT EXISTS { (m)--() } DELETE m")
    tx.run("MATCH (s:Note) WHERE s.hash IS NULL AND s.previous_paths IS NULL "
           "AND NOT EXISTS { (s)--() } DELETE s")
    tx.run("MATCH (t:Tag) WHERE NOT EXISTS { ()-[:TAGGED]->(t) } DELETE t")
    for _ in range(_FOLDER_GC_ROUNDS):
        result = tx.run("MATCH (f:Folder) WHERE NOT EXISTS { ()-[:IN_FOLDER]->(f) } "
                        "AND NOT EXISTS { ()-[:LINKS_TO]->(f) } DETACH DELETE f")
        if not result.consume().counters.nodes_deleted:
            break


def _clear_note(tx: ManagedTransaction, path: str) -> None:
    """Remove a note's outgoing edges and sections. Chunks stay: the vector store owns them (ADR-016)."""
    tx.run("MATCH (n:Note {path: $path})-[r:LINKS_TO|EMBEDS|TAGGED|IN_FOLDER]->() DELETE r", path=path)
    tx.run("MATCH (n:Note {path: $path})-[:HAS_SECTION]->(s:Section) DETACH DELETE s", path=path)


class Neo4jGraphStore:
    """GraphStore over Neo4j. `Note.hash` is written last, in the same transaction (ADR-014).

    Deleting a note turns the links that pointed at it into links to a gap (`MissingNote`), keeping their link
    keys, so the indexer can still find those notes and relink them. A hashless note exists only between
    `record_move` and the upsert of the moved note.
    """

    def __init__(self, uri: str, user: str, password: str, database: str | None = None):
        self._driver = GraphDatabase.driver(uri, auth=(user, password))
        self._db = database

    def close(self) -> None:
        self._driver.close()

    def _read(self, query: str, **params) -> list:
        return self._driver.execute_query(query, params, database_=self._db).records

    def _write(self, work, *args) -> None:
        with self._driver.session(database=self._db) as session:
            session.execute_write(work, *args)

    def ensure_schema(self) -> None:
        for statement in constraints_cypher():
            self._driver.execute_query(statement, database_=self._db)

    def note_hashes(self) -> dict[str, str]:
        return {r["path"]: r["hash"] for r in
                self._read("MATCH (n:Note) WHERE n.hash IS NOT NULL RETURN n.path AS path, n.hash AS hash")}

    def previous_paths(self) -> dict[str, str]:
        return {r["key"]: r["path"] for r in self._read(
            "MATCH (n:Note) WHERE n.previous_paths IS NOT NULL UNWIND n.previous_paths AS key "
            "RETURN key, n.path AS path")}

    def upsert_note(self, graph: NoteGraph) -> None:
        self._write(self._upsert, graph)

    @staticmethod
    def _upsert(tx: ManagedTransaction, g: NoteGraph) -> None:
        tx.run("MERGE (n:Note {path: $path}) SET n.title = $title, n.mtime = $mtime, "
               "n.frontmatter_error = $fm", path=g.path, title=g.title, mtime=g.mtime, fm=g.frontmatter_error)
        _clear_note(tx, g.path)
        if g.folders:
            tx.run("UNWIND $folders AS fp MERGE (:Folder {path: fp})", folders=list(g.folders))
            chain = zip(g.folders, g.folders[1:], strict=False)             # (parent, child), outermost first
            pairs = [{"child": child, "parent": parent} for parent, child in chain]
            tx.run("UNWIND $pairs AS p MATCH (c:Folder {path: p.child}), (q:Folder {path: p.parent}) "
                   "MERGE (c)-[:IN_FOLDER]->(q)", pairs=pairs)
            tx.run("MATCH (n:Note {path: $path}), (f:Folder {path: $deepest}) MERGE (n)-[:IN_FOLDER]->(f)",
                   path=g.path, deepest=g.folders[-1])
        if g.tags:
            tx.run("MATCH (n:Note {path: $path}) UNWIND $tags AS name MERGE (t:Tag {name: name}) "
                   "MERGE (n)-[:TAGGED]->(t)", path=g.path, tags=list(g.tags))
        sections = [{"id": s.id, "heading_path": s.heading_path, "level": s.level,
                     "chunks": [vector_id(c.id, g.hash) for c in s.chunks]} for s in g.sections]
        if sections:
            tx.run("MATCH (n:Note {path: $path}) UNWIND $sections AS s "
                   "CREATE (sec:Section {id: s.id, note_path: $path, heading_path: s.heading_path, "
                   "level: s.level}) "
                   "CREATE (n)-[:HAS_SECTION]->(sec) WITH sec, s UNWIND s.chunks AS cid "
                   "MERGE (c:Chunk {id: cid}) SET c.note_path = $path, c.hash = $hash "
                   "MERGE (sec)-[:HAS_CHUNK]->(c)",
                   path=g.path, sections=sections, hash=g.hash)
        _write_links(tx, g.path, list(g.links))
        # the commit marker (ADR-014)
        tx.run("MATCH (n:Note {path: $path}) SET n.hash = $hash", path=g.path, hash=g.hash)
        _collect_garbage(tx)

    def relink(self, path: str, links: list[ResolvedLink]) -> None:
        def work(tx: ManagedTransaction) -> None:
            _write_links(tx, path, links)
            _collect_garbage(tx)
        self._write(work)

    def delete_note(self, path: str) -> None:
        def work(tx: ManagedTransaction) -> None:
            _clear_note(tx, path)
            tx.run("MATCH (o:Note)-[r:LINKS_TO|EMBEDS]->(n:Note {path: $path}) WHERE o <> n "
                   "MERGE (m:MissingNote {target: coalesce(r.target_key, r.target_name)}) "
                   "CREATE (o)-[g:LINKS_TO]->(m) SET g = properties(r) DELETE r", path=path)
            tx.run("MATCH (n:Note {path: $path}) DETACH DELETE n", path=path)
            _collect_garbage(tx)
        self._write(work)

    def record_move(self, old: str, new: str) -> None:
        def work(tx: ManagedTransaction) -> None:
            def keys(note_path: str) -> list[str]:
                row = tx.run("MATCH (n:Note {path: $path}) RETURN coalesce(n.previous_paths, []) AS keys",
                             path=note_path).single()
                return list(row["keys"]) if row else []

            merged = sorted({*keys(new), *keys(old), note_key(old)})
            tx.run("MATCH (o:Note {path: $old}) REMOVE o.previous_paths", old=old)
            tx.run("MERGE (n:Note {path: $new}) SET n.previous_paths = $keys", new=new, keys=merged)
        self._write(work)

    def sources_linking(self, keys: set[str], names: set[str]) -> set[str]:
        records = self._read(
            "MATCH (n:Note)-[r:LINKS_TO|EMBEDS]->() WHERE r.target_key IN $keys OR r.target_name IN $names "
            "RETURN n.path AS path UNION "
            "MATCH (n:Note) WHERE any(k IN coalesce(n.excluded_keys, []) WHERE k IN $keys) "
            "OR any(x IN coalesce(n.excluded_names, []) WHERE x IN $names) RETURN n.path AS path",
            keys=sorted(keys), names=sorted(names))
        return {r["path"] for r in records}

    def gaps(self) -> list[Gap]:
        return [Gap(r["target"], r["count"]) for r in self._read(
            "MATCH (:Note)-[r:LINKS_TO]->(m:MissingNote) RETURN m.target AS target, count(r) AS count "
            "ORDER BY count DESC, target")]

    def orphans(self) -> list[str]:
        return [r["path"] for r in self._read(
            "MATCH (n:Note) WHERE n.hash IS NOT NULL AND NOT EXISTS { (o:Note)-[:LINKS_TO|EMBEDS]->(n) "
            "WHERE o <> n } RETURN n.path AS path ORDER BY path")]
