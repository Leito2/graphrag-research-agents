# Review — GRA-005 (M5 + M6, MVP part): `deep-research` with the web

**Verdict:** pass. The real `deep-research` run on the live vault with SearXNG and P0 completed on 2026-11-25:
thread `d9095dee13cb49aba32517b39609465d`, 1 vault claim ("You already know") and 8 web claims ("New"), every
claim supported by the `judge`, approved by the user and written to `99 - Research Agent/`. Verify found three
bugs in this repo (F8, F9, F10, all fixed) and needed P0's F8 fix (open in the `llm-gateway` repo).

**Reviewed at:** commit `ed3a5bd`, T1–T9 plus thirteen fixes (five during apply, eight in verify), 2026-11-25. **Scope:** REQ-57 – REQ-67,
plus system REQ-05, REQ-07, REQ-09, REQ-12, REQ-14 and REQ-21 and GRA-004 REQ-49 – REQ-55 for the
`deep-research` mode.

## Gates

| Gate | Result |
|---|---|
| `uv run pytest -q --cov` | 374 passed, 2 skipped (symlink cases need privilege on Windows); coverage 90.05% |
| `uv run pytest -m integration -q` (Neo4j test on 7688, Postgres 17, real e5, pinned SearXNG, P0 mock, local HTTP server with planted pages) | 38 passed |
| `ruff check`, `lint-imports` | clean; 3 contracts kept (the core imports neither `httpx` nor `trafilatura`) |
| Real run on the live vault with SearXNG and P0 | written after approval; see "Real run" below |

## Requirement coverage

| REQ | Tests | Level | Result |
|---|---|---|---|
| 57 | `test_req_57_planner_queries_are_stripped_cut_to_four_and_become_the_web_queries`, `test_req_57_with_consent_the_planner_gets_the_vault_evidence_as_delimited_data`, `test_req_57_an_unusable_plan_searches_the_topic_and_marks_the_planner_degraded`; routing `test_req_14_deep_research_planning_goes_to_vault_analyst`, `..._analyzed_goes_to_planner` | agent (fakes) + unit | pass |
| 58 | `test_req_58_without_consent_the_planner_gets_the_topic_and_no_vault_text`, `test_req_58_and_65_a_flagged_claim_citing_vault_and_web_goes_to_the_web_only_with_consent` | agent | pass |
| 59 | 15 `test_req_59_*`: 4 queries × 5 results, canonical dedup, 8 pages, 20,000 characters, 1 s between queries (`test_searxng.py`), `robots.txt` once per host and blocking, redirects, schemes, user agent (`test_web_fetch.py`); `test_req_59_the_pinned_searxng_container_answers_the_json_api_through_the_real_adapter` | unit + adapter + integration | pass |
| 60 | `test_req_60_kept_page_becomes_untrusted_web_evidence_after_one_untrusted_extract_call`, `test_req_60_irrelevant_page_and_fenced_json_are_not_listed_and_summary_is_cut_to_2000_chars` | unit | pass |
| 61 | `test_req_61_flagged_page_is_dropped_as_prompt_injection`, `test_req_61_blocked_call_and_unfetchable_page_are_listed_as_dropped`, `test_req_61_failed_extraction_is_not_extractable_and_degrades_the_step`, `test_req_61_a_page_flagged_as_injection_is_dropped_listed_and_never_cited`, `test_req_61_a_blocked_injection_raises_untrusted_content_blocked`, `test_req_61_other_errors_propagate`, `test_req_61_planted_pages_are_read_by_the_real_fetcher_and_p0_flags_the_injection` | unit + adapter + agent + integration (real P0 heuristic) | pass |
| 62 | 13 `test_req_62_*`: SearXNG errors, status, invalid JSON, timeouts (`test_searxng.py`); not-extractable pages (`test_web_fetch.py`); no usable page and failed search degrade and name `searxng`, targeted rounds degrade only on a real failure (`test_web_researcher.py`); `test_req_62_searxng_down_gives_a_vault_only_degraded_note_that_names_the_provider` (agent); `test_req_62_searxng_down_gives_a_vault_only_note_that_names_the_failed_provider` (integration) | unit + adapter + agent + integration | pass |
| 63 | 7 `test_req_63_*` in `test_fact_auditor.py` (web evidence support only, never stale, URL never reaches the index; vault evidence still stale-checked; only vault notes are sources; an excluded note next to web evidence is refused) | unit | pass |
| 64 | 9 `test_req_64_*` in `test_fact_auditor.py` (one judge call per mixed claim, untrusted, claim then vault then web as data, agreeing gives no finding, no usable verdict degrades, one bad verdict hides no other finding); `test_req_64_a_contradicting_web_page_is_a_low_note_vs_web_finding_with_both_citations`, `test_req_64_a_claim_the_judge_could_not_compare_keeps_its_section_and_degrades_the_auditor` (agent) | unit + agent | pass |
| 65 | `test_req_65_a_flagged_vault_only_claim_is_retrieved_again_and_never_searched`, `test_req_65_a_flagged_web_claim_is_searched_on_the_web_with_its_own_text`, `test_req_58_and_65_*`; `test_req_65_deep_research_open_high_finding_below_bound_goes_to_targeted`, `test_req_65_deep_research_loop_bound_goes_to_finalize` | agent + unit | pass |
| 66 | `test_req_66_note_groups_claims_in_three_sections_and_cites_web_as_title_link`, `test_req_66_note_frontmatter_lists_providers_and_titles_fall_back_to_the_url_and_escape_brackets` | agent | pass |
| 67 | 8 `test_req_67_*` in `test_agents_cli.py` (preview and approve, reject, `--no-prompt` then `resume`, degraded providers shown, missing key, gateway failures, `--mode`, settings) | CLI (fakes) | pass |
| 05 | `test_req_05_*` for `ask` cover the shared draft; a deep-research run with no claim left renders `body=None` through the same writer | agent | pass |
| 07, 54 | `test_req_67_gateway_failures_in_research_exit_like_ask_and_name_the_thread`, `test_req_54_deep_research_thread_resumes_in_a_second_process_and_the_note_is_written_once` | CLI + integration (Postgres, two processes) | pass |
| 09 | REQ-60 and REQ-61 tests: every page call carries `X-Untrusted-Content: true`, flagged pages are dropped, web evidence is `untrusted` | unit + integration | pass |
| 12 | `test_req_54_deep_research_thread_resumes_*` checks that the only new file is inside the output folder | integration | pass |
| 14 | 8 `test_req_14_deep_research_*` in `test_leader.py` | unit | pass |
| 21 | `test_req_58_*`, `test_req_63_an_excluded_note_cited_next_to_web_evidence_is_refused` | agent + unit | pass |

EARS coverage of the GRA-005 scope: 100% (REQ-57 – REQ-67, each with at least two tests).

## Real run

Topic: "GraphRAG: how does it combine knowledge graphs with retrieval-augmented generation?", default settings
(`local` retrieval, `PLANNER_ALIAS=fast`, `VAULT_CLOUD_CONSENT=true`), SearXNG `2026.11.23-a7163d091` on 8888.

| Thread | Result |
|---|---|
| `48d2dc62…` | stopped (exit 2): the Planner call got Groq's 400 `Failed to validate JSON` and P0 returned it as final (P0 F8) |
| `48511a5a…` | same with `PLANNER_ALIAS=smart` (Google failed first, then the same Groq 400) |
| `2d76122e…` | crashed in `web_researcher`: a result URL without a host reached httpx (F8 below, fixed in `d68cbc8`) |
| `d9095dee…` | reached approval; printing the note crashed on a redirected cp1252 stdout (F9, fixed in `03cc2a7`). The note was read from the Postgres checkpoint, shown to the user, approved with `resume --approve` and written |

For the last two runs P0 ran with the `llm-gateway` F8 fix from its working tree (not yet committed there): a
Groq 400 about JSON now moves to the next link. Calls of the written run: `fast` 1 (502 after the whole chain gave
invalid structured output, so the Planner was `degraded` and the round searched the topic text, as REQ-57 says),
`extract` 4 (Google, one fallback to Groq), `smart` 1 (Google), `judge` 9 (Ollama gemma3:4b). One page was
dropped as "not extractable: invalid url" (a relative `/go/v1/…` link from a SearXNG engine). No contradiction
was found, so the note has no "Contradicts your notes" section. `confidence: degraded` (step `planner`),
`degraded_providers: []`. The three failed threads never reached approval and were left as they are (user's
decision).

## Deviations from the approved design

1. **T6 and T7 landed in one commit** (`2ee4e57`, about 840 lines with tests, over the 400-line budget).
   `DeepSteps` and the three-section note share the `ResearchAgent` seam, so a T6-only commit had no test at its
   seam.
2. **`AskAgent` became `ResearchAgent`.** One graph runs both modes, routed by `leader.next_step` on
   `state.mode`. `start` takes `mode`.
3. **Targeted web rounds run with `fallback=False`** (`224f9ea`). A targeted round that finds nothing usable is
   not a SearXNG failure, so it no longer marks `searxng` degraded; a failed search still does.
4. **SSRF guard in the fetcher** (`c70fc97`, design §4). Every request and redirect is checked; a non-global
   address is `NotExtractable("private address")`. `allow_private=True` exists for the integration fixture only.
5. **In the integration fixture the `extract` alias points at `fast`**, because the P0 mock config has no
   `extract` alias. The real run uses P0's own `extract` chain.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | fixed | SearXNG answered but no page was usable, and the note was not degraded (REQ-62 gap) | fixed in `16f91af` |
| F2 | fixed | The fetcher followed links and redirects to private addresses (SSRF) | fixed in `c70fc97`; tests in `test_web_fetch.py` |
| F3 | fixed | A targeted round that found nothing marked `searxng` degraded | fixed in `224f9ea` |
| F4 | info | DNS rebinding: the address is checked before the connection, so a host that resolves differently between the check and the connect is a residual risk | accepted for the MVP; pinning the resolved address in the transport is a follow-up |
| F5 | info | REQ-64 and the `guardrail_blocked` path are covered by unit and agent tests only. P0's heuristic does not flag a planted contradiction, and the mock cannot block on demand | accepted |
| F6 | info | With consent, a flagged claim citing vault and web is searched again on the web only, not on the vault | accepted (REQ-65 wording: "on the web for a claim that cites the web") |
| F7 | info | The T9 subagent ran `ruff format .` across 60 files during apply | reverted by the user before verify; not committed |
| F8 | fixed | A search result URL with an http(s) scheme and no host crashed the web round (`ValueError: unknown url type: '/robots.txt'`) | fixed in `d68cbc8`: `NotExtractable("invalid url")`, nothing requested; and at the source in `2104c8c`: the SearXNG adapter skips results without an absolute http(s) URL, so they take no page slot. Tests: `test_req_59_results_without_an_absolute_http_url_are_skipped`, `test_req_61_a_url_without_a_host_is_not_extractable_and_requests_nothing` |
| F9 | fixed | `print(note)` raised `UnicodeEncodeError` when stdout is redirected on Windows (cp1252), after the run had reached approval | fixed in `03cc2a7`: the CLI reconfigures stdout and stderr to UTF-8. Test: `test_req_67_a_note_a_redirected_windows_stdout_cannot_encode_is_still_shown_and_decided` |
| F10 | fixed | Every load of a checkpoint warned "Deserializing unregistered type … will be blocked in a future version" for the research contracts | fixed in `2f554f8`: `checkpoint_serde()` allows LangGraph's safe types plus the `contracts` models only, set on `PostgresSaver`. A blocked type would come back as a dict that `ResearchState` rebuilds, so nothing broke, but every resume logged it. Test: `test_req_54_a_deep_research_thread_round_trips_a_checkpoint_that_loads_only_registered_types` |
| F11 | open (P0) | P0 F8 (GRA-004 review): a Groq 400 about JSON ends the chain. It stopped the first two real runs at the Planner | fix written in the `llm-gateway` working tree by its own session, not committed yet |
| F12 | minor | The note's `#` heading cuts the topic at 80 characters mid-word ("…retrieval-augmented generati") | open; cosmetic |
| F13 | minor | A claim can cite the same heading twice when the draft lists two chunks of it | open; dedupe citations in `note.render` |
| F14 | info | The whole `fast` chain answered invalid structured output for the Planner on this topic | accepted: the Planner degrades to the topic text (REQ-57); `PLANNER_ALIAS` can point elsewhere |
| F15 | fixed | `/code-review`: P0 blocking the draft or a judge call as an injection (`UntrustedContentBlocked`) ended the run with a traceback | fixed in `b944d53`: a blocked draft is a degraded `draft` step; a blocked judge call has no verdict. Tests: `test_req_61_a_draft_the_gateway_blocks_as_injection_ends_at_approval_with_a_degraded_note`, `test_req_64_a_judge_call_the_gateway_blocks_as_injection_has_no_verdict_and_stops_nothing` |
| F16 | fixed | `/code-review`: the 10 s page timeout applied per read, and the body had no size cap | fixed in `a369972`: the page is streamed, refused past 2 MB, and cut at a whole-page deadline. Tests: `test_req_59_a_body_past_the_byte_cap_*`, `test_req_59_a_page_that_drips_past_the_total_deadline_*` |
| F17 | fixed | `/code-review`: robots.txt was not checked on a redirect target | fixed in `19fda02` (+ `5158761`, import order): redirects are followed by hand, at most 5, with robots.txt and the address check on every hop. Tests: `test_req_59_a_redirect_to_a_page_that_robots_txt_disallows_is_not_requested`, `test_req_59_more_than_five_redirects_are_not_extractable` |
| F18 | fixed | `/code-review`: a non-auth 400 on one page's extract call ended the whole run | fixed in `ed3a5bd`: the port error `LLMRequestRejected(status)` (`GatewayRequestError` subclasses it); that page is dropped, while 401 and 403 still end the run. Tests: `test_req_61_a_page_whose_extract_call_the_gateway_rejects_*`, `test_req_61_a_gateway_rejection_for_credentials_ends_the_round`, `test_req_61_a_rejected_request_is_the_core_port_error_with_its_status` |
| F19 | minor | `/code-review` nits, open: P0 injection flags on the draft completion are not acted on; one unresponsive SearXNG engine degrades the note's confidence; without consent a targeted web query is model-written claim text; untrusted text can contain the `<<< >>>` delimiters; a robots.txt answering 401 or 403 allows everything | open; follow-ups |
