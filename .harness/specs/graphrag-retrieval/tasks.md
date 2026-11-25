# Tasks — GRA-003 (M3): GraphRAG retrieval and graph tools

**Inputs:** `requirements.md` (spec gate 2026-11-25), `design.md` (design gate 2026-11-25).
Same rules as GRA-002: tests first at the seams of design §9, only the listed files, under 400 lines with tests,
all gates before each local commit, no push.

```
T1 ─► T2 ─► T3 ─► T4 ─► T5 ─► T6
```

### T1 · `GraphQuery` port, fake, Neo4j adapter and the graph tools
**REQ:** 40, 46 · **Estimate:** ~380
- `core/ports.py` (M): `GraphQuery`.
- `core/testing/fakes.py` (M): `FakeGraphQuery`, built over `FakeGraphStore` and `FakeVectorStore`.
- `core/graph/tools.py` (A): five typed tools with `MAX_ROWS`.
- `adapters/neo4j_query.py` (A): constant Cypher with `$parameters` and `LIMIT $limit`.
- `tests/contract/test_graph_query_contract.py` (A); `core-tests/test_graph_tools.py` (A).

### T2 · Local retriever
**REQ:** 39, 41 · **Estimate:** ~250
- `core/retrieval/local.py` (A): `LocalRetriever(vectors, embedder, graph_query, k, per_note, via_tags)`.
- `core-tests/test_local_retriever.py` (A).

### T3 · Communities with GDS
**REQ:** 42 · **Estimate:** ~350
- `core/ports.py` (M): `CommunityStore`, `Community`.
- `core/testing/fakes.py` (M): `FakeCommunityStore` (connected components as communities).
- `adapters/neo4j_communities.py` (A): projection, seeded Leiden write, `Community` nodes, fingerprint, `gds.version()`
  check.
- `docker-compose.yml` (M): GDS plugin on `neo4j-test` and `neo4j-eval`. `.github/workflows/ci.yml` (M): the same
  on the CI service.
- `tests/contract/test_community_store_contract.py` (A).

### T4 · Summary refresh and the `communities` commands
**REQ:** 43 · **Estimate:** ~300
- `core/communities.py` (A): `plan_refresh()` (pure) and `refresh_summaries(store, llm, embedder, alias)`.
- `services/evaluation/.../__main__.py` (M): `communities --snapshot`. `services/ingest/.../__main__.py` (M):
  `communities`.
- Tests: `test_req_43_*`, plus both CLIs with fakes.

### T5 · Global retriever
**REQ:** 44, 45 · **Estimate:** ~300
- `core/retrieval/global_.py` (A): pre-selection (top 8), map with the answering alias, `community:<id>` Evidence,
  fingerprint and summary checks.
- `core/answering/answerer.py` (M): `cited_notes` resolves community evidence through an injected membership.
- Tests: `test_req_44_*`, `test_req_45_*`.

### T6 · Modes in the evaluation run and the B0 comparison
**REQ:** 47 · **Estimate:** ~300
- `core/eval/metrics.py` (M): `compare()`. `core/eval/run.py` (M): the result carries `baseline` and `vs_baseline`.
- `adapters/results_fs.py` (M): `latest_baseline()`.
- `services/evaluation/.../wiring.py` and `__main__.py` (M): modes `local`, `local+tags` and `global`.
- Tests: `test_req_47_*`, CLI with fakes, and an integration run of `local` on the fixture vault.

---

After T6: **verify** writes `review.md`, then **archive**.
