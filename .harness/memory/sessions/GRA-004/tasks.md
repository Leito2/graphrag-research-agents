# Tasks — GRA-004 (M5, MVP part): the `ask` research agent

**Inputs:** `requirements.md` (REQ-48 – REQ-56) and `design.md` (approved 2026-11-25 with its seams, §8).

**Rules for every task:**
- TDD at the approved seams only: one test, then the code that makes it pass.
- Each task stays under 400 lines of diff.
- Gates before each local commit: `ruff`, `lint-imports`, and `pytest --cov` at 80% or more.
- Integration tests run only in T8.

| Task | What | REQ | Seam / validation | Model |
|---|---|---|---|---|
| T1 | Additive contract changes (§3) and the `ask` branch of `leader.next_step` (§2 table) | 14, 50 (loop bound) | `next_step`: every row of the routing table; the existing `deep-research` tests stay green | Haiku 5.5 high |
| T2 | `FactAuditor`: the stale check through `GraphQuery.chunks`, one `judge` call per claim, invalid output counted as unsupported, community evidence skipping the hash check | 49 | `FactAuditor.audit` with `FakeGraphQuery` and `ScriptedLLM` | Sonnet 5.5 high |
| T3 | `AskSteps` (`analyst`, `draft`, `audit`, `finalize`): targeted re-retrieval, the 2k evidence cap, models and degraded steps, removed claims; `note.render` and `note.filename` | 48, 50, 51, 52, 05, 08 | Through T5's `AskAgent` seam. T3 lands with a minimal driver test of the same seam, or merges into T5 if the diff allows. | Sonnet 5.5 high |
| T4 | Port `NoteWriter`, `FsNoteWriter`: containment, no symlinks or junctions, exclusive create, numeric suffix, output folder created | 55, 12 | `FsNoteWriter.write` on `tmp_path`, including a junction on Windows | Sonnet 5.5 high |
| T5 | `services/agents` package: the LangGraph graph, the `interrupt` human node, `InMemorySaver`, `AskAgent.start` and `resume`; pinned dependencies | 48, 50 – 54, 07 | `AskAgent` with fakes: full loop; reject writes nothing; resume repeats nothing (count of LLM calls); `GatewayUnavailable` keeps the thread | Sonnet 5.5 high |
| T6 | `AgentSettings` (`.env`, key with `repr=False`), wiring on the live index, CLI `ask`, `resume`, `pending`, exit codes | 53, 07 | `main(argv, env, build, prompt)` with fakes | Sonnet 5.5 high |
| T7 | `python -m ingest communities` (gateway settings optional for other commands) | 56 | `ingest main(["communities"])` on fakes | Haiku 5.5 high |
| T8 | Integration: the Postgres checkpointer across two processes, a P0 mock round trip, the planted stale and unsupported cases, a CI test that the vault is untouched; the gateway mock fixture kills its process tree | 54, 12, 49 | `pytest -m integration` with `postgres` and `neo4j-test` up | Sonnet 5.5 high |

**Verify:** `review.md` with REQ-48 – REQ-56 traced (EARS coverage 100%), plus a real `ask` run on the live vault
once the gateway key is set.
