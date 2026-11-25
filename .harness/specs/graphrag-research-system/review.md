# Review — GRA-001 (M1): vault indexing

**Verdict:** pass, with the deviations and open items listed below. **Reviewed at:** commit after `ae216f4`
(tasks T1–T9, 2026-11-24/25). **Scope:** REQ-02, REQ-15 – REQ-20, as stated in `requirements.md`.
REQ-21 is outside GRA-001; see "Requirement coverage".

## Gates

| Gate | Result |
|---|---|
| `uv run pytest -q --cov` (unit + contract on fakes) | 93 passed, 21 deselected; coverage 87.5% (gate: 80%) |
| `uv run pytest -m integration -q` (real Neo4j 2026.10.2 and real e5 model) | 21 passed |
| `uv run ruff check .` | clean |
| `uv run lint-imports` | 3 contracts kept, 0 broken |
| Diff size per task (limit 400 lines) | see "Findings" |

## Requirement coverage

| REQ | Tests | Level | Result |
|---|---|---|---|
| 02 create / modify | `test_req_02_modified_note_updates_chunks_and_links`, `test_req_02_creating_a_note_fills_gaps_and_folder_links`, `test_req_02_new_note_wins_basename_resolution` | unit (fakes) | pass |
| 02 rename | `test_req_02_rename_keeps_incoming_links`, `test_req_02_moving_a_folder_moves_every_note_in_it`, `test_req_02_links_with_the_old_name_follow_a_renamed_note`, `test_req_02_an_exact_path_beats_the_previous_path_map`, `test_req_02_previous_path_to_a_note_that_no_longer_exists_is_a_gap` | unit | pass |
| 02 delete | `test_req_02_delete_turns_incoming_links_into_gaps` | unit | pass |
| 02 event stream | `test_req_02_temp_file_and_rename_save_becomes_one_event` (+ 5 more in `test_watcher.py`) | unit | pass |
| 02 retrievable in 10 s | `test_req_02_saved_note_retrievable_within_10s` (real watcher, Neo4j, e5), `test_req_02_a_new_chunk_is_searchable_right_after_the_upsert` (contract) | integration | pass — measured **1.78 s** |
| 15 | `test_req_15_full_index_adds_every_eligible_note`, `test_req_15_full_index_adds_every_eligible_note_to_both_stores`, `test_req_15_full_prints_what_was_indexed` | unit + integration + CLI | pass |
| 16 | `test_req_16_excluded_folders_private_tag_and_output_folder_skipped`, `test_req_16_note_becoming_private_is_removed`, `test_req_16_settings_come_from_the_environment_with_safe_defaults`, `test_req_16_exclusions_private_tag_and_output_folder_are_configurable`, `test_req_16_a_missing_vault_path_is_a_clear_error` | unit | pass |
| 17 | `test_req_17_unresolved_links_become_gaps`, `test_req_17_orphans_listed` (contract: fake and Neo4j), `test_req_17_classify_tells_note_folder_and_missing_apart`, `test_req_17_attachments_resolve_by_basename_or_path`, `test_req_17_links_to_excluded_notes_are_not_gaps`, `test_req_17_links_are_resolved_into_note_folder_attachment_and_gap_targets`, `test_req_17_report_lists_gaps_and_orphans_on_stdout`, `test_req_17_report_can_write_json_but_never_inside_the_vault` | unit + contract + CLI | pass |
| 18 | `test_req_18_invalid_frontmatter_still_indexed_and_flagged`, `test_req_18_invalid_frontmatter_is_flagged_on_the_graph` | unit | pass |
| 19 | `test_req_19_unchanged_content_is_not_reembedded`, `test_req_19_relink_does_not_reembed`, `test_req_19_a_second_full_index_changes_nothing_and_embeds_nothing` | unit + integration | pass |
| 20 | `test_req_20_freshness_recorded_per_change`, `test_req_20_freshness_is_appended_as_json_lines_without_note_content` | unit | pass |
| 21 | none | — | **Not covered by GRA-001.** Embedding runs locally (design §8), so indexing sends no vault text out. Cloud consent and redaction apply from M2, when the first LLM call carries vault text. |

EARS coverage of the GRA-001 scope (REQ-02, 15–20): 100%. Every `REQ-xx` has at least one `test_req_<id>_*`.

## Real vault (M1 acceptance: "vault indexed; freshness measured; gaps and orphans listed")

Measured on 2026-11-25 on the user's vault (`SW-ML-AI Engineering`), Windows 11, 8 cores, Neo4j 2026.10.2 in
Docker, multilingual-e5-small fp32 on CPU.

| Measure | Result |
|---|---|
| Notes indexed | **1001** (0 frontmatter errors, 0 unreadable files) |
| Chunks embedded | **21,210**, every one with its vector in Neo4j (graph and vector store agree, ADR-016) |
| First full index | about 80 minutes of embedding in total, over three runs: two were stopped to fix bugs, and each run resumed from the committed notes |
| Embedding throughput | about 4.4 chunks/s with real chunks, about 9–10 chunks/s on uniform 1,400-character chunks (CPU-bound; Neo4j idle) |
| Re-index with nothing changed | **18 s** (1001 unchanged, 0 embedded: REQ-19 at full scale) |
| Unresolved links | **157 targets / 241 links** (493 / 764 before the table-pipe fix below) |
| Orphan notes | **122** |
| Saved note retrievable | **1.78 s** (integration test, budget 10 s) |
| Neo4j memory with the full index | about 1.0 GiB of its 1.37 GiB container limit |

The real vault found two bugs the fixtures had not:
1. **Windows long paths.** `FsVault.mtime`, and listing folders deeper than 260 characters, did not use the `\\?\`
   prefix. The first index stopped after 39 minutes. Fixed in `ed17beb`, which routes every disk access through
   one helper.
2. **Links inside Markdown tables** are written `[[Note\|alias]]`. The parser kept the backslash, so 336 targets
   turned into false gaps. Fixed in `ad9cf4d`.

## Deviations from the approved design

1. **`VaultReader.list_attachments()`** (not in design §4). The resolver needs the vault's non-note files to
   classify embeds; the design did not say where they come from.
2. **Links to excluded notes are stored, not dropped** (design §6.1 implied "no trace"). A `ResolvedLink` with
   `kind="excluded"` keeps only the normalized key and name (never the path). Without it, a note that stops
   being private could not be found again to relink its sources. Neo4j keeps them as `Note.excluded_keys` and
   `Note.excluded_names`, not as edges, and they never count as gaps.
3. **The vector index is created by `Neo4jVectorStore.ensure_collection(dim)`**, not by `constraints_cypher()`
   as ADR-016 said: its dimension depends on the embedder, and `infra/neo4j/constraints.cypher` mirrors only
   dimension-free statements. A dimension mismatch raises an error (it happened once, and was caught).
4. **A deleted note that other notes still link to stays as a hashless stub** in Neo4j. The indexer finds the
   sources to relink through the links they store; deleting the node with its edges would lose them.
5. **Embedding runs per note, not in batches of 64 across notes** (design §6.1). Simpler, same result; see risks.
6. **Freshness (REQ-20) is recorded for live events only**, not for the first full index, where "time since
   save" would measure days. `ingest report` reads the history from `metrics.jsonl`.
7. **A separate Neo4j for tests** (`neo4j-test`, port 7688, compose profile `test`). The integration tests empty
   the database on every test, which would have erased a real index. The fixture refuses port 7687 unless
   `NEO4J_TEST_ALLOW_WIPE=1` (CI sets it).
8. **`reconcile()` re-links every unchanged note** during the catch-up (cheap, no embedding), because any other
   note's change can alter how its links resolve.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | fixed | `add_custom_model` raised on a second `E5Embedder` in one process | fixed with a unit test (`ae216f4`) |
| F2 | fixed | Renaming a note relinked the old name before the new path was known | fixed during T5, covered by `test_req_02_rename_keeps_incoming_links` |
| F3 | fixed | A note that stopped being private could not be relinked (dropped links) | fixed during T5 (deviation 2) |
| F4 | info | T3 and T6 commits touch more than the listed files (`pyproject.toml`, `uv.lock` untracked) | accepted; `uv.lock` is intentionally not committed yet |
| F5 | info | Several tasks exceed the 400-line estimate once tests are counted (T4, T5, T6, T7 about 450–600 incl. tests) | accepted; no task mixed concerns |
| F6 | open | `watcher.py` coverage is 81% and `wiring.py` 54%: the real composition root and the observer are exercised only by the integration test | accepted for M1 |

## Risks and open items

- **Full-index time** is CPU-bound (about 80 minutes for the first index). Embeddings are now batched across
  notes (about 128 per call, `188fd86`), and snapshots reuse them through the embedding cache (GRA-002, ADR-020).
- **Directory deletes on Windows** may arrive without per-file events; `watch` runs `reconcile()` on start, which
  removes whatever it missed, but a running watcher can lag until restart. Not measured.
- **The real index shares nothing with the tests now**, but `make index` and `make watch` both write to the
  `neo4j` on 7687; run one at a time.
- **ADR-016 verification points** (design-amendment): the pinned image supports the vector index (yes);
  index updates are visible right after commit (yes, contract test); heap with the real vectors is in the
  real-vault section.
