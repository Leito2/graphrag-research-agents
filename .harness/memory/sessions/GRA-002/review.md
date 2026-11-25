# Review — GRA-002 (M2): evaluation harness and baseline B0

**Verdict:** pass for the harness. The scored B0 results on the real vault are still open (see "Open"): they need
the `agents-p4` gateway key and the supervisor's hand review of the 10% sample. **Reviewed at:** commit after
`927a07f` (tasks T1–T9, 2026-11-25). **Scope:** REQ-22 – REQ-38, plus the system requirements REQ-05, 07, 08, 21,
24 that apply here.

## Gates

| Gate | Result |
|---|---|
| `uv run pytest -q --cov` | 146 passed; coverage about 90% (gate: 80%) |
| `uv run pytest -m integration -q` (Neo4j test database, real e5, P0 in test mode) | 23 passed |
| `uv run ruff check .`, `uv run lint-imports` | clean; 3 contracts kept |
| P0 (`llm-gateway`) | 372 + 5 tests passing after the `smart_local` / `X-Gateway-Degraded` change (`67d35f3` in P0) |

## Requirement coverage

| REQ | Tests | Level | Result |
|---|---|---|---|
| 05 | `test_req_05_no_supporting_evidence_means_insufficient_evidence`, `test_req_33_vector_mode_cites_or_abstains` | unit | pass |
| 07 | `test_req_07_gateway_without_provider_raises_gateway_unavailable`, `test_req_07_an_unreachable_gateway_is_unavailable_too` | adapter (httpx mock transport) | pass |
| 08 | `test_req_08_every_claim_cites_evidence_and_uncited_sentences_are_dropped` | unit | pass |
| 21 | `test_req_21_vault_text_is_redacted_before_sending` (+ technical text left alone) | unit | pass |
| 22 | `test_req_22_every_call_records_alias_provider_model_and_tokens_without_text` | unit | pass |
| 23 | `test_req_23_vault_text_goes_to_the_local_alias_without_consent`, `test_req_23_refused_when_no_local_alias` | unit | pass |
| 24 | `test_req_24_excluded_note_text_is_refused` | unit | pass |
| 25 | `test_req_25_snapshot_outside_repo_and_vault_with_manifest`, `test_req_25_eval_home_inside_the_repository_or_the_vault_is_refused` | adapter | pass |
| 26 | `test_req_26_run_refuses_a_changed_snapshot`, `test_req_26_commands_refuse_a_changed_snapshot` | unit + CLI | pass |
| 27 | `test_req_27_repository_artifacts_contain_no_note_text`, `test_req_35_results_keep_aggregates_in_the_repo_and_answers_outside`, the CLI review test | adapter + CLI | pass |
| 28 | `test_req_28_mix_within_five_points` | unit | pass |
| 29 | `test_req_29_generator_family_differs_from_answerer`, `test_the_answerer_family_must_differ_from_the_generator_family` | unit | pass |
| 30 | `test_req_30_metrics_blocked_until_sample_reviewed`, `test_req_30_31_generate_review_and_apply_verdicts` | unit + CLI | pass |
| 31 | `test_req_31_rejected_questions_excluded_and_rates_reported` | unit | pass |
| 32 | `test_req_32_hidden_links_seeded_removed_and_kept_as_truth` | unit | pass |
| 33 | `test_req_33_vector_mode_retrieves_top_k_chunks_as_evidence`, `test_req_33_vector_mode_cites_or_abstains` | unit | pass |
| 34 | `test_req_34_modes_share_prompt_alias_and_k` | unit | pass |
| 35 | `test_req_35_report_per_type_and_mode` | unit | pass |
| 36 | `test_req_36_degraded_judgment_invalidates_the_run` | unit | pass |
| 37 | `test_req_37_judge_agreement_reported` | unit | pass |
| 38 | `test_req_38_pipeline_runs_against_the_gateway_mock` | integration (P0 subprocess, `GW_ENV=test`) | pass |

EARS coverage of the GRA-002 scope: 100%.

## Deviations from the approved design

1. **`LLMOutputError` in the port.** P0 answers `502 invalid_structured_output` when no link produces the JSON the
   schema asks for, even after its one repair. The REQ-38 run found this. The core now treats it as a failed
   answer or judgment, counts it, and marks the run invalid. Before the change, the run crashed.
2. **The run is also invalid** when an answer (not only a judgment) is degraded, or when the answerer shares the
   generator's model family (REQ-29 is enforced at run time as well as at generation).
3. **Judge agreement (REQ-37)** compares the judge's verdict on each sampled question and expected answer, read
   against its source notes, with the human verdict. The design said "verdict on the expected answer"; adding
   the sources is what makes that verdict meaningful.
4. **`Snapshotter.create(notes, date)`** computes the snapshot id from the content instead of receiving it.
5. **`VaultReader` gained nothing here.** `FsVault` got one `on_disk` helper for Windows long paths (a GRA-001 bug
   found by the real index).
6. **`smart_local` in the CI copy of P0** does not exist until the P0 commit `67d35f3` is pushed. The CI test does
   not need it: it runs with consent on, and the adapter treats the mock as degraded even without the header.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | fixed | P0's 502 on invalid structured output crashed the run | fixed (deviation 1), covered by unit and E2E tests |
| F2 | fixed | Commits with lint errors slipped in twice (piping exit codes) | process fixed: a `set -e` gate script runs before every commit |
| F3 | info | T6 and T8 exceed 400 lines once tests are counted (about 450 and 500) | accepted; each stayed one concern |
| F4 | open | The unanswerable-coverage threshold (`UNANSWERABLE_MAX_SCORE=0.9` on Neo4j's 0..1 cosine score) is a guess | to calibrate on the first real set; the hand review measures it |

## Open (needs the supervisor)

- **Gateway key:** create `agents-p4` in P0 (`python scripts/new_key.py agents-p4 fast smart smart_local judge
  extract vision`) and set `LLM_GATEWAY_KEY` in P4's `.env`.
- **The first real set:**
  - run `make up PROFILE=eval`, then `eval-snapshot`, `eval-hidden`, `eval-index` and `eval-generate` (about
    300 questions);
  - review the 30-question sample in `EVAL_HOME/sets/v0/review.jsonl`;
  - run `make eval`.
  The B0 numbers that come out are the baseline every GraphRAG mode will be compared with.
- **Push** of the P0 commit `67d35f3`, so CI and the local P0 agree.
