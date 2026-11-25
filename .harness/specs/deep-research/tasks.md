# Tasks — GRA-005 (M5 + M6, MVP part): `deep-research` with the web

**Inputs:** `requirements.md` (REQ-57 – REQ-67) and `design.md` (approved 2026-11-25 with its seams, §6).

**Rules for every task:**
- TDD at the approved seams only: one test, then the code that makes it pass.
- Each task stays under 400 lines of diff.
- Gates before each local commit: `ruff`, `lint-imports`, and `pytest --cov` at 80% or more.
- Integration tests run only in T9.

| Task | What | REQ | Seam / validation | Model |
|---|---|---|---|---|
| T1 | Additive contract changes (§3: `Status` `analyzed`/`planned`, `Evidence.title`, `Citation.section`, `DroppedPage`, providers) and the rewritten `deep-research` branch of `leader.next_step` (§2 table) | 14, 65 (loop bound) | `next_step`: every row of the table; the `ask` tests stay green | Haiku 5.5 high |
| T2 | The untrusted path: `LLM.complete(untrusted)`, `Completion.flags`, `UntrustedContentBlocked`, `VaultAwareLLM` pass-through, `GatewayLLM` header, flags and `guardrail_blocked`; `ScriptedLLM` records `untrusted` | 09, 61 | `GatewayLLM` with `httpx.MockTransport`; `VaultAwareLLM` with `ScriptedLLM` | Sonnet 5.5 high |
| T3 | Ports `WebSearch` and `PageFetcher`, `FakeWebSearch`, `FakePageFetcher`, `canonical_url`, `WebResearcher.round` | 59, 60, 61, 62 | `WebResearcher.round` with fakes and `ScriptedLLM` | Sonnet 5.5 high |
| T4 | `SearxngSearch` and `HttpPageFetcher` adapters, `trafilatura` pinned, SearXNG image pinned in Compose | 59, 62, 06 | the adapters with `httpx.MockTransport` and a fake clock | Sonnet 5.5 high |
| T5 | `FactAuditor`: web evidence skips the stale check, vault-only `sources`, `untrusted` judge call; `contradictions(claims)` | 63, 64 | `FactAuditor.audit` / `contradictions` with `FakeGraphQuery` and `ScriptedLLM` | Sonnet 5.5 high |
| T6 | `DeepSteps` (planner, web, targeted, draft, finalize), `build_research_messages`, `Answerer(build=…)`, `analyst` status for deep-research, three sections in `render` | 57, 58, 62, 65, 66 | through T7's `ResearchAgent` seam; T6 lands with a minimal driver test of that seam, or merges into T7 if the diff allows | Sonnet 5.5 high |
| T7 | `AskAgent` → `ResearchAgent`, the deep-research nodes in the graph, `start(mode=…)` | 57 – 66 | `ResearchAgent.start(topic, mode="deep-research")` with fakes and `InMemorySaver` | Sonnet 5.5 high |
| T8 | Settings (`PLANNER_ALIAS`, `EXTRACT_ALIAS`, `SEARXNG_URL`), wiring, CLI `research` | 67 | `main(argv, env, build, prompt)` with fakes | Sonnet 5.5 high |
| T9 | Integration: a local HTTP server with planted pages (an injection, a contradiction, a page that needs JavaScript), real `HttpPageFetcher`, P0 mock, Postgres across two processes; SearXNG container smoke test | 61, 62, 64, 66, 12 | `pytest -m integration` with `postgres`, `neo4j-test` and `searxng` up | Sonnet 5.5 high |

**Verify:** `review.md` with REQ-57 – REQ-67 traced (EARS coverage 100%), plus a real `research` run on the live
vault with SearXNG.
