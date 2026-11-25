# Review — GRA-003 (M3): GraphRAG retrieval and graph tools

**Verdict:** pass for the code. The scored B2/B3 numbers on the real vault are still open: they follow the first real
GRA-002 set (gateway key and hand review). **Reviewed at:** commit `ea6540a` (T1–T6, 2026-11-25). **Scope:** REQ-39
(as amended) – REQ-47.

## Gates

| Gate | Result |
|---|---|
| `uv run pytest -q --cov` | 167 passed; coverage about 89.5% |
| `uv run pytest -m integration -q` (Neo4j 2026.10.2 with GDS 2026.10.2, real e5, P0 mock) | 29 passed |
| `ruff`, `lint-imports` | clean; 3 contracts kept |

## Requirement coverage

| REQ | Tests | Level | Result |
|---|---|---|---|
| 39 | `test_req_39_local_mode_adds_linked_neighbors_and_reranks`, `test_unused_neighbor_slots_go_back_to_the_seeds` | unit | pass |
| 40 | `test_req_40_expansion_skips_folders_gaps_and_excluded_and_caps_neighbors` | contract (fake + Neo4j) | pass |
| 41 | `test_req_41_tag_variant_fills_the_same_cap` (contract and retriever) | contract + unit | pass |
| 42 | `test_req_42_communities_use_note_to_note_links_only`, summary carry-over test | contract (fake + Neo4j GDS Leiden) | pass |
| 43 | `test_req_43_only_changed_communities_are_summarized`, degraded summaries not stored | unit + CLI | pass |
| 44 | `test_req_44_global_maps_top_communities_and_cites_them` | unit | pass |
| 45 | `test_req_45_global_refuses_stale_or_missing_summaries` | unit | pass |
| 46 | `test_req_46_tools_answer_with_bounded_rows` (contract), `test_req_46_graph_tools_are_parameterized_read_only_and_capped`, `test_req_46_every_graph_tool_query_is_read_only_and_bounded` | contract + unit | pass |
| 47 | `test_req_47_report_difference_to_b0_in_points`, `test_req_47_the_latest_valid_b0_run_on_the_same_snapshot_set_and_alias_is_the_baseline`, local-mode CLI and E2E runs | unit + adapter + integration | pass |

EARS coverage of the GRA-003 scope: 100%.

## Deviations from the approved design

1. **REQ-39 amended (supervisor-approved, `45662dd`).** Ranking all candidates with the same vector similarity
   returns exactly B0's chunks. Seeds and neighbors are now ranked separately, with half of k reserved for
   neighbor chunks. `neighbor_share=0` reproduces B0, and a test proves it.
2. **Design §3 wording fixed:** neighbors with the *fewest* incoming links come first, as ADR-022 intended (hubs
   last).
3. **`ingest communities` (live index) moves to GRA-004**, where the agents service owns the gateway settings.
   `evaluation communities` covers the evaluation index now.
4. **Citation precision for the global mode** is resolved by the retriever (`cited_notes`), not by `Answer`,
   which stays mode-agnostic. Recall@10 is reported as `None` for the global mode, because it does not predict
   links.
5. **PageRank's projection** is created and dropped around each call (a GDS catalog entry, not a database
   write). The drop statement is kept apart from the read-only tool queries.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | fixed | REQ-39 as written made B2 identical to B0 | amended with supervisor approval |
| F2 | info | The global map step costs up to 8 calls per question; 30 global questions are about 240 calls per run | accepted (ADR-024); exact cache in P0 helps repeat runs |
| F3 | open | The global pre-selection can miss a relevant community; no recall check yet | measure on the first real set |
