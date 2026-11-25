# Design — GRA-003 (M3): GraphRAG retrieval and graph tools

**Inputs:** `proposal.md` (spec gate decisions), `requirements.md` (REQ-39 – REQ-47, spec gate 2026-11-25), GRA-001 and
GRA-002 code. **Architecture:** hexagonal (ADR-012). New decisions: ADR-022 – ADR-025.

## 1. Shape

```
 services/evaluation (run --mode vector|local|local+tags|global; communities)
        │
        ▼
 core: retrieval.LocalRetriever ── ports: VectorStore, Embedder, GraphQuery ◄─ neo4j_query (Cypher, GDS)
       retrieval.GlobalRetriever ─ ports: CommunityStore, Embedder, VaultAwareLLM ◄─ neo4j_communities (GDS Leiden)
       communities.refresh (pure decisions: which summaries to regenerate)
       graph.tools (typed wrappers, row caps) ─ port: GraphQuery
       eval.metrics.compare (pp difference to B0)
```

Every mode keeps the GRA-002 contract: `retrieve(question) -> list[Evidence]`, followed by the shared `Answerer`
with the same prompt, alias and k (REQ-34). `rank_notes()` is kept for link prediction.

## 2. Ports (new)

```python
class GraphQuery(Protocol):                         # read-only (REQ-10, REQ-46)
    def neighbors(self, notes: list[str], per_note: int, via_tags: bool = False) -> dict[str, list[str]]
    def chunks(self, notes: list[str]) -> list[EmbeddedChunk]        # with their stored vectors
    def backlinks(self, note: str, limit: int) -> list[str]
    def shortest_path(self, source: str, target: str, max_hops: int) -> list[str]
    def orphans(self, limit: int) -> list[str]
    def unresolved(self, limit: int) -> list[Gap]
    def central(self, limit: int) -> list[tuple[str, float]]         # PageRank

class CommunityStore(Protocol):
    def compute(self) -> str                       # runs Leiden, stores note → community; returns the index fingerprint
    def communities(self) -> list[Community]        # id, members, members_hash, summary, summary_hash, fingerprint
    def save_summary(self, community_id: str, summary: str, members_hash: str, vector: list[float]) -> None
    def fingerprint(self) -> str                    # hash of the current (path, hash) set of indexed notes
```

The fakes extend `FakeGraphStore` and `FakeVectorStore`. Both ports get contract suites run on the fake and on Neo4j.

## 3. Local mode (REQ-39 – REQ-41, ADR-022)

1. Seeds are the top-k chunks of B0 (`k = 8`). The seed notes are their distinct notes.
2. `neighbors(seed_notes, per_note = 5)` returns notes linked by `LINKS_TO` in either direction, between two
   `Note` nodes with a hash (REQ-40: never `Folder`, `MissingNote` or excluded links).
   - If a seed has more neighbors than the cap, the ones with the fewest incoming links come first, so hubs
     (index and overview notes) do not crowd out specific notes.
   - With `via_tags` (REQ-41, mode `local+tags`), notes that share a tag fill the rest of the same cap.
3. The seed notes' chunks and `chunks(neighbors)` are ranked separately, by the cosine between the query vector
   (embedded once) and each stored chunk vector (spec gate decision 1).
   - The Evidence takes the best `k - m` seed chunks and the best `m` neighbor chunks, with `m = k / 2` by
     default (`neighbor_share`).
   - Unused neighbor slots go back to the seeds.
   - REQ-39 amendment of 2026-11-25: one shared ranking would return exactly B0's chunks.
4. The extra cost is one Cypher query for the neighbors, one for their chunks, and in-memory cosine. No LLM call.

## 4. Communities and summaries (REQ-42, REQ-43, ADR-023)

- **`compute()`:**
  - `gds.graph.project` takes `Note` nodes that have a hash, with an undirected `LINKS_TO` between notes only.
  - `gds.leiden.write` stores `Note.community` (final level only, spec gate decision 3, seeded).
  - `(:Community {id, members_hash})` nodes and `IN_COMMUNITY` edges are rebuilt.
  - The graph projection is dropped afterwards.
  - Notes without links form no community and are reported, not summarized.
- **`members_hash`** is the SHA-256 of the sorted `(path, note hash)` pairs of the members.
- **`refresh`** (pure, in the core) compares each community's `members_hash` with the hash stored next to its
  summary. Only changed or new communities are summarized (REQ-43), with the `extract` alias through
  `VaultAwareLLM` (consent, redaction).
- **The summary input** is the members' titles, tags and the first chunk of each note, up to a character budget.
- **Each summary** is embedded with e5 and stored on the `Community` node.
- **Fingerprint (REQ-45):** `compute()` stores the index fingerprint on a `(:CommunityRun {fingerprint})` node.
  The global mode refuses to answer when the stored fingerprint differs from the current one, or when any
  community lacks a summary. Its message names the command to run.
- **Commands:**
  - `python -m evaluation communities --snapshot <id>` builds the evaluation index's communities;
  - `python -m ingest communities` builds the live index's, for GRA-004.

## 5. Global mode (REQ-44, ADR-024)

1. **Pre-selection.** The question is embedded, and the communities are ranked by the cosine to their summary
   vector. Only the top `m = 8` go to the map step. Mapping every community would cost about 40 calls per
   question; with 30 global questions that is about 1,200 calls per run on the free tier.
2. **Map.** For each of the m summaries, the answering alias returns
   `{"relevant": bool, "partial_answer": str}` (one call each, `carries_vault_text=True`).
3. **Evidence.** Each relevant partial answer becomes `Evidence(locator="community:<id>", summary=partial)`.
4. **Reduce.** The shared `Answerer` answers from that Evidence (REQ-34): same prompt, same alias, and every claim
   cites communities.
5. **Citation precision** for community evidence counts the members of each cited community that are in the
   question's sources. `Answer.cited_notes` resolves `community:<id>` through the store's membership.

## 6. Graph tools (REQ-46)

- **Five functions in `core/graph/tools.py`.** Each takes typed parameters, clamps `limit` to `MAX_ROWS = 50`, and
  calls the `GraphQuery` port.
- **The Cypher** lives in `researchadapters/neo4j_query.py`:
  - every query is a constant string with `$parameters`;
  - every query ends in `LIMIT $limit`;
  - a test runs each one through `is_read_only()`.
- The agents use the tools in GRA-004, and MCP exposes them at the end of the MVP.

## 7. Evaluation (REQ-47)

- `run --mode local|local+tags|global` builds the corresponding retriever on the evaluation index.
- **Baseline comparison.** `eval.metrics.compare(result, baseline)` returns the pp difference per question type
  for correctness, citation precision and abstention.
  - The baseline is the latest valid `vector` result in `eval/results/` with the same snapshot, set version and
    answering alias.
  - The run prints the comparison and stores it in the result file. Without a valid baseline it says so and
    reports none.
- **GDS everywhere it is needed (ADR-025).**
  - The compose services `neo4j-test` and `neo4j-eval` get `NEO4J_PLUGINS: '["graph-data-science"]'`.
  - The CI Neo4j service gets the same environment variable.
  - Contract tests that need GDS skip with a clear reason when `gds.version()` fails.

## 8. Alternatives considered

| Decision | Chosen | Rejected and why |
|---|---|---|
| Local expansion (ADR-022) | One hop over `LINKS_TO` both ways, capped per seed, hubs last | **Two hops:** reaches most of a 1,000-note vault through course index notes; noise. **Personalized PageRank from the seeds:** stronger, but slower and harder to explain; a later variant. |
| Re-rank | Stored e5 vectors (gate decision 1) | **Cross-encoder:** extra model and CPU; measured later. |
| Community storage (ADR-023) | `Note.community` + `Community` nodes with summary and vector in Neo4j | **Summaries in files under EVAL_HOME:** a second store to keep in sync with the graph; the live index needs them too. |
| Global map size (ADR-024) | Top 8 communities by summary similarity | **Map every community:** about 40 calls per question. **Reduce over summaries only (no map):** loses the per-community reading of the question. |
| GDS in test/eval (ADR-025) | Plugin in every Neo4j that runs Leiden; GDS tests skip without it | **Leiden in Python (networkx/igraph) in the adapter:** a second implementation to keep identical to production. |

## 9. Requirement → test traceability (planned)

| REQ | Test | Level |
|---|---|---|
| 39 | `test_req_39_local_mode_adds_linked_neighbors_and_reranks` | unit (fakes) |
| 40 | `test_req_40_expansion_skips_folders_gaps_and_excluded_and_caps_neighbors` | contract (fake + Neo4j) |
| 41 | `test_req_41_tag_variant_fills_the_same_cap` | unit + contract |
| 42 | `test_req_42_communities_use_note_to_note_links_only` | contract (Neo4j + GDS) |
| 43 | `test_req_43_only_changed_communities_are_summarized` | unit |
| 44 | `test_req_44_global_maps_top_communities_and_cites_them` | unit |
| 45 | `test_req_45_global_refuses_stale_or_missing_summaries` | unit |
| 46 | `test_req_46_graph_tools_are_parameterized_read_only_and_capped` | contract + unit |
| 47 | `test_req_47_report_difference_to_b0_in_points` | unit |

## 10. Tasks (preview)
T1 `GraphQuery` port, fake, Neo4j adapter and the tools (REQ-40, REQ-46) · T2 local retriever (REQ-39, REQ-41) ·
T3 `CommunityStore` with GDS, fake, compose and CI plugins (REQ-42) · T4 summary refresh and the `communities`
commands (REQ-43) · T5 global retriever (REQ-44, REQ-45) · T6 modes in the evaluation run and the B0 comparison
(REQ-47).

## 11. Risks
- **The global pre-selection** may drop a relevant community. A recall check on the global questions' source
  folders is included in the report.
- **Leiden results vary between runs** unless seeded. The seed is fixed and stored next to the fingerprint.
- **The plugin download at container start** needs network. CI and the first local start depend on it; later
  local starts reuse the volume.
