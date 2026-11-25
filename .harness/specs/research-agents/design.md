# Design — GRA-004 (M5, MVP part): the `ask` research agent with human approval

**Inputs:**
- `proposal.md` (spec gate decisions of 2026-11-25).
- `requirements.md` (REQ-48 – REQ-56, approved 2026-11-25).
- The GRA-001 – GRA-003 code.

**Architecture:** hexagonal (ADR-012). LangGraph lives only in `services/agents` (CLAUDE.md). New decisions:
ADR-026 – ADR-030.

## 1. Shape

```
 python -m agents ask "…" | resume <thread_id> [--approve|--reject]       (services/agents: CLI, settings, wiring)
        │
        ▼
 services/agents/graph.py ── LangGraph StateGraph[ResearchState] + checkpointer (Postgres; in-memory in tests)
        │  nodes are thin: each calls one core step and returns the state update
        ▼
 core: research.leader.next_step (pure routing, ask branch)
       research.ask.AskSteps     analyst · draft · audit · finalize      ── ports: Retriever, VaultAwareLLM
       research.audit.FactAuditor  stale (content hash) + unsupported (judge) ── port: GraphQuery.chunks
       research.note.render / filename                                   (pure Markdown)
       port NoteWriter ◄── researchadapters.fs_writer.FsNoteWriter (the only write path, REQ-12)
```

## 2. Flow and routing (REQ-48 – REQ-51, ADR-026)

```
 vault_analyst ─► draft ─► fact_auditor ─┬─ open high findings and iteration < max ─► vault_analyst (targeted)
                                         └─ otherwise ─► finalize ─► human (interrupt) ─┬─ approve ─► writer ─► end
                                                                                         └─ reject ─► end
```

The PLAN put the Fact-Auditor before synthesis. In `ask`, the auditor needs claims to check support, so it runs on
the draft and the loop goes back to retrieval (ADR-026).

`leader.next_step(state)` gains an `ask` branch. The status values say which step finished last:

| `status` | next |
|---|---|
| `planning` (new thread) | `vault_analyst` |
| `researching` (evidence gathered) | `draft` |
| `synthesizing` (draft ready) | `fact_auditor` |
| `auditing`, with open high findings and `iteration < max_iterations` | `vault_analyst` |
| `auditing`, otherwise | `finalize` |
| `awaiting_human`, `approved is None` | `human` |
| `awaiting_human`, `approved` | `writer` / `end` |
| `done` or `error` | `end` |

Routing stays pure state inspection (REQ-14). The `deep-research` branch is unchanged until GRA-005.

## 3. Core steps (`research/ask.py`)

`AskSteps(retriever, answerer, auditor, clock)`; each method takes the state and returns an update.

- **`analyst`:**
  - First pass: `retriever.retrieve(question)`.
  - Later passes (REQ-50): one `retrieve(claim.text)` per flagged claim. The results are merged with the
    existing evidence, deduplicated by `Evidence.id`, and capped at `2k = 16` items: the newest targeted items
    first, then the original ones.
  - Increments `iteration` on every pass after the first.
- **`draft`:** `answerer.answer(question, evidence)`.
  - The claims become `ResearchNote.citations`: one `Citation(claim, evidence_ids)` per claim.
  - With no claims, the draft says "insufficient evidence" (REQ-05).
- **`audit`:** `auditor.audit(claims)` returns findings (§4).
- **`finalize`** (REQ-51, REQ-52):
  - Removes the claims with open high findings and moves them to `note.removed_claims` with their reason.
  - Sets `confidence`: `degraded` if anything was removed or any call was degraded, otherwise `high`.
  - With no claim left, `body=None` (insufficient evidence).
  - Sets `status = awaiting_human`.

**Models and degraded steps.** Every step reads `VaultAwareLLM.records` added since it started. It appends the
models to `state.models` and its own name to `state.degraded_steps` when a record is degraded (REQ-52). Records
never hold text (REQ-22).

### Contract changes (`research/contracts.py`, additive)
- `ResearchState`: `retrieval_mode: str = "local"`, `models: list[str]`, `degraded_steps: list[str]`,
  `created_at: str`.
- `ResearchNote`: `question: str`, `removed_claims: list[RemovedClaim]` with `RemovedClaim(claim, reason)`, and
  `reason` one of `stale` or `unsupported`.
- `AuditFinding` gains `claim_index: int | None` and widens `kind` with `unsupported` and `stale`.
  - `evidence_ids` becomes a tuple of one or more ids.
  - The existing two-id kinds stay valid.

## 4. Fact-Auditor (REQ-49, ADR-028)

`FactAuditor(graph_query, llm, judge_alias)`, with `audit(claims) -> list[AuditFinding]` (each claim carries its cited evidence):

1. **Stale check:**
   - For vault evidence with a `note#heading` locator, `graph_query.chunks(notes)` returns the current chunks.
   - A cited evidence is stale when its chunk id is gone or `sha256(text)` differs from its `content_hash`.
   - It costs one Cypher query per audit and no LLM call.
   - Community evidence (`community:<id>`) has no chunk and skips this check.
2. **Support check:**
   - One `judge` call per claim not already stale, with the claim and its cited evidence, delimited as data.
   - Schema `{supported: bool, reason: str}`, through `VaultAwareLLM` (consent, exclusions, redaction:
     REQ-13, REQ-21).
   - A `false` verdict is `unsupported`.
   - No usable verdict is `unverified` (F7, amended at verify): an `LLMOutputError`, output that is not the
     schema, or a verdict from a degraded completion (the mock fallback). The claim gets one more retrieval, in
     case the judge comes back, and is removed with reason `unverified` if it is never checked. The audit step
     then lists `fact_auditor` in `degraded_steps`.
3. Each failing claim yields one high-severity finding with `claim_index`.

## 5. Durability, approval and the CLI (REQ-53, REQ-54, ADR-027, ADR-030)

- **Graph:** `StateGraph(ResearchState)`, with one node per step and a conditional edge on `next_step`. It is
  compiled with a checkpointer:
  - `PostgresSaver` on `CHECKPOINTER_DSN`, with `setup()` on first use;
  - `InMemorySaver` in unit tests.
  - A checkpoint is written after every node, so a resumed thread repeats no completed step.
  - Versions are pinned at apply: `langgraph` 1.2.x, `langgraph-checkpoint-postgres` 3.2.x, `psycopg` 3.3.
- **Human node:**
  - Calls `interrupt({"note": rendered_markdown, "path": planned_path, "degraded_steps": [...]})`.
  - The CLI prints the note, the path and the degraded steps (REQ-52), then asks `approve? [y/N]`.
  - It resumes with `Command(resume={"approved": bool})`.
  - A reject sets `approved=False`, and the thread ends without writing (REQ-53).
- **Commands:**

  | Command | What it does |
  |---|---|
  | `ask "question" [--mode local\|local+tags\|vector\|global]` | Starts a thread; prints its `thread_id` first. |
  | `resume <thread_id> [--approve\|--reject]` | Continues a thread from its checkpoint. The flags skip the prompt (scripts, tests). |
  | `pending` | Lists threads waiting for approval. |

- **Gateway failure (REQ-07, ADR-030):**
  - `GatewayUnavailable` propagates out of the node, so LangGraph keeps the last good checkpoint.
  - The CLI prints `error: LLM gateway unavailable (…); resume with: python -m agents resume <id>` and exits 3.
  - Nothing is written, and the thread stays resumable. An investigation that hits the gateway's quota is not lost.

## 6. Writer (REQ-55, REQ-12, ADR-029)

- **Pure (`research/note.py`):**
  - `filename(note, date)` returns `YYYY-MM-DD <slug>.md`. The slug comes from the question: lower-cased, with
    `[^\w -]` removed, collapsed to 60 characters, and Unicode letters kept (Spanish questions).
  - `render(note, state)` returns Markdown:
    - frontmatter (`question`, `mode`, `date`, `thread_id`, `confidence`, `models`, `retrieval_mode`,
      `tags: [research-agent]`);
    - one paragraph per claim, followed by its citations as `[[note#Heading]]` (or `[[note]]` when the heading is
      empty);
    - `## Removed claims` and `## Suggested edits` sections, outside the body, so every body sentence still
      belongs to a claim (REQ-08).
- **Port `NoteWriter.write(name, text) -> str`**, returning the relative path written.
- **`FsNoteWriter(vault, output_dir)`:**
  - The target is `vault / output_dir / name`.
  - The write is rejected when the resolved path is outside the resolved output folder, or when any part of it is
    a symlink or junction.
  - The file is opened with mode `"x"` (exclusive). On `FileExistsError` it tries `… (2).md`, `… (3).md` and so
    on, up to 50.
  - It creates the output folder if it is missing.
  - It uses the `on_disk` long-path helper.
- **A CI test** runs the whole graph on a temporary vault and asserts that every file outside the output folder
  keeps its bytes and mtime.

## 7. Settings and wiring

- **`AgentSettings.from_env`**, read through the `.env` loader:
  - `VAULT_PATH`, `RESEARCH_OUTPUT_DIR`, `NEO4J_*`, `LLM_GATEWAY_URL`, `LLM_GATEWAY_KEY` (`repr=False`),
    `VAULT_CLOUD_CONSENT`, `VAULT_EXCLUDE`, `PRIVATE_TAG`;
  - `ANSWER_ALIAS=smart`, `JUDGE_ALIAS=judge`, `LOCAL_ALIAS=smart_local`, `ASK_RETRIEVAL=local`,
    `ASK_MAX_ITERATIONS=2`, `CHECKPOINTER_DSN`.
- **Wiring:** reuses the GRA-002/003 adapters on the live index (`NEO4J_URI`): `Neo4jVectorStore`,
  `Neo4jGraphQuery`, `Neo4jCommunityStore`, the e5 embedder, `GatewayLLM` behind `VaultAwareLLM`, and
  `FsNoteWriter`.
- **`python -m ingest communities` (REQ-56):** `store.compute()`, then the core `refresh_summaries` with the
  `extract` alias. It prints the same summary line as the evaluation command. The ingest settings gain the gateway
  variables (optional for the other commands).

## 8. Seams under test (TDD; to confirm at the design gate)

| Seam | Catches | Misses |
|---|---|---|
| `leader.next_step(state)` | every `ask` transition, the loop bound, reject and approve | nothing beyond routing |
| `FactAuditor.audit(claims)` (FakeGraphQuery, ScriptedLLM) | stale and unsupported claims, invalid judge output, community evidence | real judge quality |
| `AskAgent.start(question)` / `resume(thread_id, decision)` in `services/agents`: the compiled graph with fakes and `InMemorySaver` | the whole loop: REQ-48 – REQ-54, degraded marking, no repeated steps after resume, gateway failure keeping the thread | Postgres serialization (integration) |
| `FsNoteWriter.write(name, text)` (temporary directory) | traversal, symlinks and junctions, exclusive create, suffixes, untouched vault | — |
| `agents.__main__.main(argv, env, build, prompt)` | preview, approve and reject prompts, exit codes, `pending` | — |
| `ingest.__main__.main(["communities"])` | REQ-56 on fakes | GDS (covered by the GRA-003 contract suites) |
| Integration: the Postgres checkpointer plus the P0 mock | REQ-54 across processes, a real gateway round trip | — |

Pure helpers (`render`, `filename`) are tested through the Writer and the agent, not on their own.

## 9. Tasks preview (for the tasks phase)
- **T1:** contracts and the leader's `ask` branch. Haiku 5.5 high.
- **T2:** FactAuditor. Sonnet 5.5 high.
- **T3:** `AskSteps` and note rendering. Sonnet.
- **T4:** `FsNoteWriter`. Sonnet.
- **T5:** LangGraph graph, checkpointer and `AskAgent`. Sonnet.
- **T6:** settings, wiring and CLI. Sonnet.
- **T7:** `ingest communities`. Haiku.
- **T8:** integration with Postgres and P0, the planted cases, and the untouched-vault CI test. Sonnet.

Every task stays under 400 lines of diff and gets one local commit.
