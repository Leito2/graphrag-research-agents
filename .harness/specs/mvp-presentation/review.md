# Review — GRA-006: MVP close (MCP servers, demo vault, `make demo`, evaluation summary, README)

**Verdict:** pass. Every REQ in scope has tests, the gates are green, `make demo` ran end to end with both notes
approved, and the real evaluation runs B0, B2 and B3 are valid and in the README. B3 (global) works mechanically
but scores poorly; that is a result, not a defect of this feature (see "Real evaluation").

**Reviewed at:** commit `336d1e9`, tasks T1–T9 plus fixes, 2026-12-02. **Scope:** REQ-68 – REQ-77.

## Gates

| Gate | Result |
|---|---|
| `uv run pytest -q --cov` | 492 passed, 2 skipped (symlink cases need privilege on Windows); coverage 90.33% (gate: 80%) |
| `uv run pytest -m integration -q` (`neo4j-test` on 7688, real e5) | 41 passed in 3 min 11 s, after F11 and F12 were fixed |
| `uv run ruff check .`, `uv run lint-imports` | clean; 3 contracts kept (the core imports neither `mcp` nor a driver) |
| Real `make demo` | `ask` and `deep-research` reached approval; both approved and written inside `demo/vault/` (T9b) |
| Real `make eval` | B0, B2 and B3 valid on set v1 (97 questions); `docs/results/eval-summary.json` and the README table |

## Requirement coverage

| REQ | Tests | Kind | Status |
|---|---|---|---|
| 68 | `test_req_68_each_server_lists_its_tools_with_an_input_schema`, `test_req_68_a_valid_call_returns_json_built_from_the_tool_results`, `test_req_68_main_serves_the_server_chosen_on_the_command_line`, `test_req_68_unresolved_links_and_orphans_are_bounded_by_limit`, `test_req_68_notes_by_tag_includes_nested_tags_ordered_by_path_and_capped`, `test_req_68_shortest_path_connects_two_notes_and_is_bounded`, `test_req_68_community_summaries_come_largest_first_and_are_capped_by_top_k`, `test_req_68_vault_server_answers_over_real_stdio_and_survives_a_tool_error` | unit + in-memory MCP session + integration (real stdio) | pass |
| 69 | `test_req_69_search_notes_returns_at_most_8_hits_with_path_heading_score_and_text` | unit | pass |
| 70 | `test_req_70_invalid_input_is_a_tool_error_that_names_the_argument_without_a_traceback`, `test_req_70_invalid_input_names_the_argument_before_any_port_call`, `test_req_70_a_note_outside_the_index_is_rejected_naming_the_path`, `test_req_70_the_schemas_declare_the_bounds_and_the_modes`, `test_req_70_the_server_serves_a_valid_call_after_an_error`, `test_req_70_an_unexpected_failure_is_an_internal_error_with_no_detail`, `test_req_70_stale_communities_in_global_mode_say_how_to_refresh_them` | unit + MCP session | pass |
| 71 | `test_req_71_without_consent_no_result_carries_note_text`, `test_req_71_without_consent_a_tool_result_carries_no_text`, `test_req_71_without_consent_a_community_summary_is_none`, `test_req_71_a_community_hit_from_global_mode_is_note_text_and_follows_consent`, `test_req_71_with_consent_get_note_rebuilds_the_note_and_filters_by_heading` | unit + MCP session | pass |
| 72 | `test_req_72_hidden_paths_never_appear_in_any_result`, `test_req_72_a_hidden_note_gives_the_same_error_as_a_missing_one`, `test_req_72_a_path_through_a_hidden_note_is_refused_like_a_missing_one`, `test_req_72_community_members_never_list_a_hidden_note`, `test_req_72_note_infos_answer_only_for_indexed_notes`, `test_req_72_notes_by_tag_includes_nested_tags_ordered_by_path_and_bounded` | unit + contract (fake and Neo4j) | pass |
| 73 | `test_req_73_a_store_that_is_down_becomes_a_service_unavailable_naming_it`, `test_req_73_a_store_that_is_down_is_a_tool_error_naming_the_service`, `test_req_73_a_community_store_that_is_down_names_neo4j`, `test_req_73_a_gateway_that_is_down_is_a_tool_error_naming_the_gateway`, `test_req_73_an_embedder_that_cannot_load_is_named_in_search_errors`, `test_req_73_embedder_whose_model_cannot_load_raises_store_unavailable`, `test_req_73_every_neo4j_adapter_turns_a_lost_connection_into_store_unavailable`, `test_req_73_nothing_listening_raises_store_unavailable_and_does_not_retry_for_30_seconds`, `test_req_73_other_driver_errors_are_not_disguised_as_an_outage`, `test_req_73_the_real_wiring_names_neo4j_when_it_is_down` | unit + adapter | pass |
| 74 | `test_req_74_vault_holds_30_to_50_notes_of_80_to_300_words`, `test_req_74_excluded_folder_holds_notes_and_only_the_planted_private_note_is_skipped_outside_it`, `test_req_74_exactly_one_orphan_among_the_indexable_notes`, `test_req_74_exactly_one_unresolved_link_and_it_is_the_planted_one`, `test_req_74_hidden_link_pair_is_related_but_not_linked_in_either_direction`, `test_req_74_contradicted_claim_is_stated_plainly_in_its_note`, `test_req_74_one_indexed_note_links_into_the_excluded_folder_and_every_other_link_is_a_note`, `test_req_74_links_with_a_heading_point_at_a_heading_that_exists`, `test_req_74_vault_uses_obsidian_features_and_the_parser_ignores_links_in_code` | real parser and resolver over `demo/vault` | pass |
| 75 | `test_req_75_runs_wipe_schema_ingest_ask_research_in_order_and_prints_the_resume_commands`, `test_req_75_the_steps_get_an_absolute_demo_vault_and_the_demo_settings_over_the_main_ones`, `test_req_75_env_demo_holds_no_secret_and_points_at_the_demo_services`, `test_req_75_a_failing_step_stops_the_demo_with_its_exit_code`, `test_req_75_a_missing_thread_id_is_an_error_not_a_resume_command`, `test_req_75_the_default_agents_runner_keeps_the_output_and_returns_the_thread_id`, `test_req_75_resume_passes_the_thread_and_its_flag_to_the_agents_with_the_demo_settings`, `test_req_75_resume_rejects_approve_together_with_reject` | unit (recording fakes) + real run | pass |
| 76 | `test_req_76_a_guard_stops_with_2_before_any_wipe_schema_ingest_or_agents`, `test_req_76_a_resume_runs_the_same_guards` | unit | pass |
| 77 | `test_req_77_every_relative_link_and_image_of_the_readme_resolves_to_a_file`, `test_req_77_the_table_between_the_markers_equals_the_render_of_the_real_json`, `test_req_77_the_readme_embeds_the_real_demo_images`, `test_req_77_summary_holds_no_question_text_and_no_long_string`, `test_req_77_summary_holds_aggregates_per_mode_with_the_difference_to_b0`, `test_req_77_summary_writes_the_latest_run_of_each_mode`, `test_req_77_summary_refuses_modes_scored_on_different_snapshots`, `test_req_77_summary_with_a_missing_mode_exits_2_and_writes_nothing`, `test_req_77_summary_names_the_mode_with_no_run`, `test_req_77_latest_scored_is_the_newest_valid_run_of_the_mode`, `test_req_77_latest_scored_is_none_before_any_run`, `test_req_77_render_gives_the_table_for_a_summary_in_the_real_json_shape`, `test_req_77_main_replaces_only_the_text_between_the_markers_and_is_idempotent`, `test_req_77_main_without_markers_or_summary_exits_2_and_writes_nothing`, `test_req_77_relative_targets_finds_markdown_images_and_html_and_skips_urls_anchors_and_code` | unit + the real README and JSON | pass |

EARS coverage of the GRA-006 scope (REQ-68 – REQ-77): 100%. Every `REQ-xx` has at least one `test_req_<id>_*`.

## Real evaluation (T6b)

Snapshot `20261201-dcfc5d1c`, set v1: 100 questions generated through the `generate` alias (`openai/gpt-oss-120b`
on Groq, with some from its fallback `qwen3:1.7b`; neither is gemma), 97 kept after the hand review of the 10%
sample (3 rejected: 1 ambiguous, 2 wrong; `eval/sets/v1.meta.json`). Results in `eval/results/` and
`docs/results/eval-summary.json`.

| Mode | Multi-hop correct | One-hop correct | Global correct | Abstention F1 | Recall@10 |
|---|---|---|---|---|---|
| B0 `vector` | 48.3% | 58.6% | 30.0% | 0.42 | 46.5% |
| B2 `local` | 65.5% (+17.2 pp) | 41.4% (−17.2 pp) | 30.0% | 0.44 | 47.1% |
| B3 `global` | 3.4% | 0.0% | 10.0% | 0.28 | n/a |

- Nearly every answer came from the local fallback `gemma3:4b`: Google returned HTTP 503 for `gemma-4-31b-it` for
  hours. `gemma3:4b` is also the judge. Judge vs hand review on the sample: 6 of 9 agree, kappa 0.0.
- B3: the map step finds relevant communities, but its partial answers are one or two sentences and the 4B model
  answers "insufficient evidence" from them in the reduce step (local probe, 2026-12-02). 28 communities over about
  a thousand notes are coarse.

## Deviations from the approved design

1. **`MCPServer`, not `FastMCP`.** The pinned SDK is `mcp` 2.3, where `FastMCP` was renamed `MCPServer`
   (`77654e7`). Same decorator API; the core still never imports `mcp`.
2. **T1 diff was 595 lines** (budget 400), tests included. One concern (the core tool layer); accepted.
3. **The demo plans with `PLANNER_ALIAS=smart`** (`f51fe29`): the `fast` chain kept failing the Planner's
   structured output.
4. **Terminal pictures are SVG** rendered from real transcripts by `scripts/render_terminal.py` (design said
   screenshots; the SVG choice was approved at the design gate). Neo4j Browser and Obsidian pictures are PNG.
5. **The summary carries no confidence interval** (design §5 mentioned the confidence interval against B0): `eval-summary.json` holds
   point estimates and the difference to B0 in pp only.
6. **Two new P0 aliases** in the `llm-gateway` repo: `generate` (question generation, gpt-oss chain, 1024 tokens,
   `6046d74`) and `answer` (gemma only, then local `gemma3:4b`, then a degraded mock; `fb6b6bc`, `90c9521`).
   The runs used `ANSWER_ALIAS=answer` instead of the default `smart`, so a fallback never mixes answer families.
7. **100 questions, not about 300**, to keep generation and runs within free-tier limits.
8. **`unanswerable_max_score` 0.92, not 0.9** (`faf703b`), measured on generated candidates: at 0.9 every off-topic
   question scored as covered.
9. **`gemma3:4b` both answers and judges** on most questions (Google outage). Recorded as a limitation in the README.
10. **Two changes to shared code found by the real runs:** `GatewayLLM` retries 429, 502 `invalid_structured_output`
    and 504 after 30, 60 and 120 s, with a 150 s client timeout (`6ccff11`, `ee010a6`); the Answerer keeps a cited
    claim even when the model also sets `insufficient_evidence` (`22d566b`). The retry waits are set by
    `LLM_GATEWAY_RETRY_DELAYS` (default 30,60,120; empty turns retries off) (`dbe52ea`).

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | fixed | The demo printed `python -m agents resume`, which reads `.env` and cannot find the demo threads | fixed in `de2c65b`: hints name `scripts/demo.py resume` |
| F2 | fixed | REQ-74 broke once approved notes appeared in `demo/vault/99 - Research Agent/` | fixed in `de2c65b`: the test excludes the output folder, which is gitignored |
| F3 | fixed | Set v0: 4 of 10 sampled questions leaned on their source notes ("the first note", "this folder") | prompt asks for self-contained questions and a guard drops them, English and Spanish (`c0df8e4`, `054fb7d`); set v1 |
| F4 | fixed | The first B0 run mixed answer families (gpt-oss, qwen) while Google was down; the run was marked invalid as designed | `answer` alias in P0 |
| F5 | fixed | Fast 502s from the mock pushed P4 over the gateway's 60 rpm and a run aborted with 429; a 504 raced the client timeout | retries and a 150 s timeout in `GatewayLLM` |
| F6 | fixed | `gemma3:4b` set `insufficient_evidence` on most answers that had cited claims: B0 abstained on 96–100% | `22d566b` |
| F7 | open | B3 abstains on most questions, global ones included | next: longer partial answers, a finer Leiden level, a larger model; retest when Google answers |
| F8 | open | `comparison-011` in set v1 says "la nota 05"; it was not in the review sample, so the guard added later did not drop it | regenerate or review the set before the next comparison |
| F9 | info | 3 of 28 community summaries failed on the first `communities` run; the rerun summarized them and reused the other 25 | the retry works; no change |
| F10 | info | MCP from a real Claude Code session is not tried here; `vault-mcp` is covered over real stdio by the T9a integration test | the user can register `.mcp.json` from the README |
| F11 | fixed | The integration tests reached a running Ollama: the test gateway strips cloud keys, but Ollama needs none and P0 defaults to `localhost:11434`; `test_req_54` got a real `confidence: high` note instead of the mock's abstention | the fixture points Ollama at a closed port (`dbe52ea`) |
| F12 | fixed | Regression from `6ccff11`: the mock never returns structured output, so every call waited 210 s for retries and the integration suite hung | `LLM_GATEWAY_RETRY_DELAYS`, empty in the integration tests (`dbe52ea`) |

## Open (needs the supervisor)

- Rerun B0, B2 and B3 with `gemma-4-31b-it` answering and a judge outside the answerer's model when Google is stable.
- Decide on `eval/snapshot/` (real note paths, kept out of the public repo) and `eval/sets/` (outside the repo by
  design; the local copy under `eval/` is untracked).
- Push of this repo and of the `llm-gateway` commits (`6046d74`, `fb6b6bc`, `90c9521`).
