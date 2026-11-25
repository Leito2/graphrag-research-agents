# Review — GRA-004 (M5, MVP part): the `ask` research agent with human approval

**Verdict:** pass. The real `ask` run on the live vault (1001 notes) completed on 2026-11-25: thread
`eba087bce34440fca815f0dff4faf033`, 4 cited claims, all supported by the `judge`, `confidence: high`, approved by
the user and written to `99 - Research Agent/`. Verify found F7 (fixed), F9 (fixed) and two gateway issues
for P0 (F8, F10).

**Reviewed at:** commit `6f1a459`, T1–T8 plus two verify fixes, 2026-11-25. **Scope:** REQ-48 – REQ-56, plus
system REQ-05, REQ-07, REQ-08, REQ-12 and REQ-14 for the `ask` mode.

## Gates

| Gate | Result |
|---|---|
| `uv run pytest -q --cov` | 250 passed, 2 skipped (symlink cases need privilege on Windows; junction cases run); coverage 88.8% |
| `uv run pytest -m integration -q` (Neo4j test on 7688, Postgres 17, real e5, P0 mock) | 34 passed |
| `ruff`, `lint-imports` | clean; 3 contracts kept (the core does not import LangGraph) |
| Leftover processes after integration | none (the gateway mock fixture now kills its process tree) |

## Requirement coverage

| REQ | Tests | Level | Result |
|---|---|---|---|
| 48 | `test_req_48_start_reaches_approval_with_cited_claims` | agent (fakes) | pass |
| 49 | 11 `test_req_49_*` in `test_fact_auditor.py` (stale by hash, chunk gone, one index read per audit, unsupported, invalid or fenced judge JSON, community evidence, gateway not swallowed); `test_req_49_stale_citation_is_found_in_the_real_index_and_redrafted_without_a_judge_call`, `test_req_49_stale_citation_is_removed_when_no_iteration_is_left`, `test_req_49_unsupported_claim_is_removed_after_max_iterations` | unit + integration (real Neo4j) | pass |
| 50 | `test_req_50_unsupported_claim_triggers_targeted_retrieval_and_redraft`, `test_req_50_stale_citation_triggers_targeted_retrieval_without_a_judge_call`, `test_req_50_merged_evidence_keeps_the_newest_items_first_within_twice_k`, leader loop-bound tests | agent + unit | pass |
| 51 | `test_req_51_unsupported_claim_is_removed_after_max_iterations_and_the_note_is_degraded`, `test_req_05_no_claim_left_gives_insufficient_evidence` | agent + integration | pass |
| 52 | `test_req_52_degraded_completion_marks_the_note_and_names_the_step`, `test_req_52_an_answer_the_gateway_could_not_structure_is_degraded_not_silently_insufficient`, `test_req_52_degraded_steps_are_shown_before_the_prompt` | agent + CLI | pass |
| 53 | `test_req_53_reject_writes_nothing`, `test_req_53_approve_writes_one_note`, `test_req_53_ask_shows_the_note_and_path_then_writes_when_approved`, `test_req_53_ask_rejected_writes_nothing_and_ends_the_thread`, `test_req_53_no_prompt_leaves_the_thread_pending_and_resume_approve_writes_it`, settings and key tests | agent + CLI | pass |
| 54 | `test_req_54_approval_after_the_interrupt_repeats_no_model_call`, `test_req_54_and_07_gateway_failure_propagates_and_resume_continues_from_the_checkpoint`, `test_req_54_resume_*` (CLI), `test_req_54_thread_resumes_in_a_second_process_and_the_note_is_written_once` | agent + CLI + integration (Postgres, two processes) | pass |
| 55 | `test_req_55_writes_a_new_note_and_returns_its_vault_relative_path`, `test_req_55_note_has_frontmatter_and_req_08_every_claim_cites_a_heading_link`, `test_req_55_file_name_is_date_and_slug_of_the_question` | adapter + agent | pass |
| 56 | `test_req_56_summarizes_on_the_first_run_and_reuses_on_the_second`, `test_req_56_a_missing_key_exits_2_and_names_the_variable`, `test_req_56_the_other_commands_run_without_a_gateway_key`, `test_req_56_gateway_settings_are_optional_and_the_key_is_never_repr_ed` | CLI (fakes) | pass |
| 05 | `test_req_05_empty_index_gives_insufficient_evidence_without_calling_the_model`, `test_req_05_no_claim_left_gives_insufficient_evidence` | agent | pass |
| 07 | `test_req_07_gateway_failure_exits_3_names_the_thread_and_a_later_resume_completes`, `test_req_07_resume_that_hits_the_gateway_again_exits_3`, `test_req_07_a_rejected_key_exits_2_with_a_hint_and_keeps_the_thread` | CLI | pass |
| 08 | `test_req_55_note_has_frontmatter_and_req_08_every_claim_cites_a_heading_link` | agent | pass |
| 12 | 8 `test_req_12_*` in `test_fs_writer.py` (names, links and junctions, outside the vault, collisions, 50-name limit, fake parity); `test_req_12_a_full_ask_and_approve_leaves_every_file_outside_the_output_folder_untouched` | adapter + integration | pass |
| 14 | 7 `test_req_14_ask_*` in `test_leader.py` | unit | pass |

EARS coverage of the GRA-004 scope: 100%.

## Deviations from the approved design

1. **T3 and T5 landed in one commit** (`75fda17`, about 650 lines with tests, over the 400-line budget). Their
   tests share the approved `AskAgent` seam, so a T3-only commit would have had no test at its seam. T6 was about
   520 lines, about 210 of them tests.
2. **`FactAuditor.audit(claims)`** has no `evidence` argument. Each claim carries its cited evidence; design §4
   was updated.
3. **`AskAgent` has no clock.** The note's date comes from `created_at`, which the analyst sets on its first pass.
4. **The written path** is known only to the process that ran the writer, so `resume --approve` prints it.
   It is not stored in the checkpoint.
5. **`build(settings)` returns `use_mode(mode)`** instead of taking the mode. `resume` learns the mode from the
   thread, and building twice would reload e5.
6. **Neo4j's deprecation notice for `db.index.vector.queryNodes`** is hidden in the vector adapter. Moving the
   query to the `SEARCH` clause is a follow-up.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | fixed | A 502 `invalid_structured_output` from P0 made the draft look like a real "insufficient evidence", not marked degraded | fixed in `ad6bd5e` (REQ-52) |
| F2 | fixed | A 401 from P0 printed a traceback instead of a clear error | fixed in `6f1a459`: exit 2 with a hint, thread kept |
| F3 | fixed | The gateway mock fixture left uvicorn processes running after integration tests | fixed in T8 (`taskkill /T`, `killpg`) |
| F4 | fixed | First real `ask` run on the live vault (1001 notes) | done after registering `agents-p4` in P0: thread `eba087bc…` approved and written. Two earlier threads (`4f774580…`, `216f62a0…`) ran while the judge was unreachable and were rejected; nothing was written |
| F5 | info | If the writer finishes but the process dies before the checkpoint, a resume writes a second copy with a ` (2)` suffix | accepted: exclusive create never overwrites, and the window is one file write |
| F6 | info | The symlink branch of the writer is untested on this machine (no privilege); the junction branch runs | accepted |
| F7 | fixed | With Ollama down, the judge chain fell back to the mock and P0 answered 502 `invalid_structured_output`. Both claims of the real run were removed as `unsupported`, which says the evidence fails when nobody checked | fixed: no usable verdict is now `unverified`, and `fact_auditor` is a degraded step (REQ-49 and ADR-028 amended, design §4). Tests: `test_req_49_*_unverified*`, `test_req_52_a_claim_no_judge_could_check_is_removed_as_unverified_and_the_auditor_is_degraded` |
| F8 | open (P0) | Groq answers 400 `Failed to generate JSON` for structured output, and P0 returns it as a final 400 instead of trying the next link of the `smart` chain | to fix in the `llm-gateway` repo: treat it as invalid structured output (fallthrough) |
| F9 | fixed | Every `GatewayRequestError`, a 400 included, told the user to check `LLM_GATEWAY_KEY` | the key hint now shows only for 401 and 403. Test: `test_req_07_a_request_the_gateway_rejects_for_another_reason_does_not_blame_the_key` |
| F10 | open (P0) | P0's `.env` sets `GW_OLLAMA_BASE_URL=http://host.docker.internal:11434/v1`, which only resolves with P0 in Docker. Run on the host, every Ollama link times out and the `judge` falls to the mock | workaround: start P0 with `GW_OLLAMA_BASE_URL=http://localhost:11434/v1`. To fix in the `llm-gateway` repo |
