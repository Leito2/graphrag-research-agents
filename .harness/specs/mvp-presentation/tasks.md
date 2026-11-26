# Tasks — GRA-006 (MVP close): MCP servers, demo vault, `make demo` and the portfolio README

**Inputs:** `requirements.md` (REQ-68 – REQ-77) and `design.md`. The design, its seams (§7) and the SVG screenshots
were approved on 2026-11-25.

**Rules for every task:**
- TDD at the approved seams only: one test, then the code that makes it pass (`mattpocock-skills:tdd`).
- Each task stays under 400 lines of diff. The demo vault's notes in T4 are content, not code; their structure
  test is counted.
- Gates before each local commit: `ruff check`, `lint-imports`, and `pytest --cov` at 80% or more.
  Never run `ruff format .` on the whole repo.
- Integration tests run in T2 (`notes_by_tag`) and in T9.

| Task | What | REQ | Seam / validation | Model |
|---|---|---|---|---|
| T1 | `researchcore/tools`: `ToolInputError`, `ServiceUnavailable`, `Disclosure`, `VaultTools`, `GraphTools`; port error `StoreUnavailable`; `GraphQuery.notes_by_tag` in the port and `FakeGraphQuery`; a fake `CommunityStore` if none exists | 69 – 73 | `VaultTools` / `GraphTools` over fakes | Sonnet 5.5 high |
| T2 | `Neo4jGraphQuery.notes_by_tag` (nested tags); the Neo4j adapters raise `StoreUnavailable("neo4j")`, and `E5Embedder` raises `StoreUnavailable("embedder")` | 72, 73 | integration on `neo4j-test`; the embedder with a missing model | Sonnet 5.5 high |
| T3 | `services/mcp` (package `mcp_servers`): `mcp` SDK pinned, `vault_server` / `graph_server`, `python -m mcp_servers vault|graph`, wiring, `mcp` forbidden in the core's import contract | 68, 70, 73 | the SDK's in-memory client session | Sonnet 5.5 high |
| T4 | `demo/vault` (30–50 notes on RAG, with the planted cases) and `demo/README.md` | 74 | the real parser and resolver over `demo/vault` | Sonnet 5.5 high |
| T5 | `.env.demo`, `scripts/demo.py` (guards, wipe, schema `demo`, ingest, ask, research, `resume`), `make demo` | 75, 76 | `main(argv, env, run_ingest, run_agents)` with recording fakes | Sonnet 5.5 high |
| T6 | `python -m evaluation summary` → `docs/results/eval-summary.json` (aggregates only). Then the real `make eval` runs for B0, B2 and B3. **Needs the user's 10% review first** | 77 | `summary` over fake result files | Sonnet 5.5 high |
| T7 | `scripts/render_terminal.py` (`rich`, dev dependency) and the screenshots: terminal SVGs from real runs, Neo4j Browser in the built-in browser, Obsidian by the user | — | a transcript renders to an SVG that holds its text | Haiku 5.5 high |
| T8 | README rewrite (PLAN §12, cut to the MVP), `scripts/readme_table.py`, the README test | 77 | the real README and JSON: the table matches, links and images resolve | Sonnet 5.5 high |
| T9 | Integration: `python -m mcp_servers vault` over real stdio on `neo4j-test`; then a real `make demo` up to approval | 68, 75 | `pytest -m integration`; a real run | Sonnet 5.5 high |

**Order:** T1 → T2 → T3 → T4 → T5. T6 waits for the user's review. T7 and T8 come after T5 and T6, then T9.

**Verify:** `review.md` with REQ-68 – REQ-77 traced (EARS coverage 100%), the MCP server tried from Claude Code
against the demo index, and a real `make demo`.
