# Design amendment — ADR-016: Neo4j vector index for the MVP

**Status:** accepted (design gate, 2026-11-24); edits below applied. **Date:** 2026-11-24. **Feature:** GRA-001 (M1).
**Changes:** design.md §1, §3, §5, §9, §11, §12, §13, §14 and tasks.md T7, T9 (listed below). `requirements.md`
is **not** touched: no requirement names a vector store.
**Supersedes, for the MVP only:** the "Vector store" row of design.md §12 (Qdrant behind `VectorStore`).
ADR-INH-004 stays accepted as the post-MVP target.

## Context
The MVP was re-scoped on 2026-11-24 (PLAN §13, "MVP"): M1 → B0/B2/B3 → `ask` + web-only `deep-research`.
M4 (concept layer, Graphiti, hybrid search) is out of the MVP. The approved design picked Qdrant because
"M4's hybrid search needs Qdrant's sparse and dense fusion" (design.md §12). Within the MVP, that reason
does not apply.

## Decision
In the MVP, chunk vectors live in Neo4j as `Chunk.embedding` (384 floats, multilingual-e5-small), served by a
native vector index. A new adapter, `researchadapters/neo4j_vectors.py::Neo4jVectorStore`, implements the
existing `VectorStore` port. The port, its fake and its contract suite are unchanged, so Qdrant can return later
as one more adapter, without touching `researchcore`.

```cypher
CREATE VECTOR INDEX chunk_embedding IF NOT EXISTS
FOR (c:Chunk) ON c.embedding
OPTIONS {indexConfig: {`vector.dimensions`: 384, `vector.similarity_function`: 'cosine'}};
```

The index statement is added to `constraints_cypher()` and mirrored in `infra/neo4j/constraints.cypher`.
The dimension comes from the embedder, as before.

## Consequences
- **One store fewer.** The `qdrant` service leaves the `core` profile (about 300 MB of RAM), and so does
  `QDRANT_URL` from `.env.example`. The service stays in `docker-compose.yml` under a `qdrant` profile.
- **B2 is a single query.** The vector seeds and the `LINKS_TO` expansion run in one Cypher statement, with no
  join across stores.
- **ADR-014 is unchanged.** Vectors and the graph are still written through two ports in two transactions, in the
  same order (vectors first, then `Note.hash` as the commit marker). Startup reconcile is still needed for
  edits made while the watcher was down. Merging both writes into one transaction is possible later, as an
  optimization, but this amendment does not do it.
- **Hybrid search after the MVP (M4)** has two paths, decided then:
  (a) Neo4j full-text index (Lucene) + the vector index, fused with RRF in the core;
  (b) Qdrant sparse + dense through the same `VectorStore` port (ADR-INH-004).

## Alternatives considered
| Option | Why not now |
|---|---|
| Keep Qdrant (approved design) | A second service, dual writes and a cross-store join for B2, all to serve a feature (M4 hybrid) that is outside the MVP. |
| Build T7 on Qdrant now and migrate in M4 | Code written to be thrown away; the swap costs the same later because of the port. |
| ChromaDB embedded | No graph join either, and it is meant for tests and the no-Docker mode (PLAN §4.5). |

## To verify during T7
- The pinned Neo4j image (T6) supports `CREATE VECTOR INDEX` with these options and `db.index.vector.queryNodes`.
- Whether vector-index updates are visible right after commit or are eventually consistent. This affects
  `test_req_02_saved_note_retrievable_within_10s`. If they are eventually consistent, measure the lag and
  include it in the freshness budget (design.md §10).
- Peak heap with the vectors loaded. The estimate is about 15 MB for ~10,000 chunks × 384 × 4 bytes, against
  `heap_max 512m`. This figure is an estimate, not a measurement.

## Exact edits after approval
**design.md**
- §1 "In scope": "chunk vectors in Qdrant" → "chunk vectors in Neo4j's vector index (ADR-016)".
- §3 diagram and module table: `researchadapters.qdrant_vectors` → `researchadapters.neo4j_vectors`;
  `qdrant_vectors.py` → `neo4j_vectors.py`.
- §5: replace the **Qdrant** paragraph with the index above and `Chunk.embedding`; `note_path` filtering
  becomes a `MATCH` on the chunk's note.
- §9: "the Dockerized Neo4j and Qdrant" → "the Dockerized Neo4j".
- §11: drop `QDRANT_URL`; pin only the `neo4j` image in this task.
- §12: "Vector store" row → "Neo4j vector index behind `VectorStore` (ADR-016)"; move Qdrant to the
  alternatives, with the reasons from this document.
- §13: REQ-02 integration level → "watcher + Neo4j".
- §14: CI `integration` job → a Neo4j service container only.
- Header: "ADR-013 – ADR-015" → "ADR-013 – ADR-016 (ADR-016 approved <date>)".

**tasks.md**
- T7 title → "Neo4j vector adapter, e5 embedder, VectorStore contract". Files: `adapters/neo4j_vectors.py` (A)
  instead of `qdrant_vectors.py`; `qdrant-client` is dropped from `pyproject.toml`; the contract suite is
  parametrized over `FakeVectorStore` and `Neo4jVectorStore`; the `docker-compose.yml` change moves `qdrant` to
  its own profile instead of pinning it; `.env.example` drops `QDRANT_URL`.
- Header validation: `docker compose up -d neo4j qdrant` → `docker compose up -d neo4j`.
- T9: the CI `integration` job uses a Neo4j service container only.

**Elsewhere:** `.harness/memory/decisions.json` gets ADR-016 as `accepted`; `CLAUDE.md` drops Qdrant from the
`make up` comment.
