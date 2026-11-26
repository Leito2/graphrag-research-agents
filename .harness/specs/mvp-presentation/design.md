# Design — GRA-006 (MVP close): MCP servers, demo vault, `make demo` and the portfolio README

**Inputs:**
- `proposal.md`, with the spec gate decisions of 2026-11-25.
- `requirements.md`: REQ-68 – REQ-77, approved 2026-11-25.
- Existing code:
  - the ports `GraphQuery`, `VectorStore`, `CommunityStore` and `Embedder`;
  - the retrievers `vector`, `local` and `global`;
  - `VaultPolicy` (`is_indexable`) and `CloudPolicy`;
  - the agents' wiring;
  - the evaluation CLI (`python -m evaluation run`).

**Architecture:** hexagonal (ADR-012). New decisions: ADR-035 – ADR-037.

## 1. Shape

```
 Claude Code / any MCP client ──stdio──► python -m mcp_servers vault | graph     (services/mcp: FastMCP adapter)
                                                │ thin: one decorated function per tool, errors → tool errors
                                                ▼
 core: researchcore.tools.VaultTools   search_notes · get_note · backlinks · unresolved_links · orphans · notes_by_tag
       researchcore.tools.GraphTools   shortest_path · community_of · community_summaries
       researchcore.tools.Disclosure   what a result may carry (consent, excluded, private)    (REQ-71, REQ-72)
 ports: GraphQuery (+ notes_by_tag) · VectorStore · CommunityStore · Embedder · retrievers (vector/local/global)

 make demo ──► scripts/demo.py ──► guards (REQ-76) ──► ingest.main(["full"], env) ──► agents.main(["ask"|"research", …, "--no-prompt"], env)
                                  .env.demo over .env: VAULT_PATH=demo/vault, NEO4J_URI=…7688, checkpoints in schema `demo`

 make eval-summary ──► python -m evaluation summary ──► docs/results/eval-summary.json ──► README table (REQ-77)
 scripts/render_terminal.py ──► docs/images/*.svg (rich)                                ──► README images
```

## 2. Core tool layer (ADR-035)

The tool logic lives in the core, in `researchcore/tools/`, as plain classes over the ports. It holds the input
validation, the privacy rules and the result shapes. `services/mcp` only adapts it to the MCP SDK. The same tools
can then be tested without MCP, and reused by the API (M7).

```python
class ToolInputError(ValueError): ...        # argument name + reason (REQ-70)
class ServiceUnavailable(RuntimeError): ...  # service name: "neo4j" | "embedder" | "gateway" (REQ-73)

@dataclass(frozen=True)
class Hit:      path: str; heading: str; score: float; text: str | None      # text None without consent
@dataclass(frozen=True)
class NoteView: path: str; title: str; tags: list[str]; headings: list[str]; text: str | None

class VaultTools:
    def __init__(self, retrievers: Callable[[str], Retriever], query: GraphQuery, disclosure: Disclosure): ...
    def search_notes(self, q: str, mode: str = "local") -> list[Hit]          # ≤ 8 (REQ-69)
    def get_note(self, path: str, heading: str | None = None) -> NoteView     # from the index's chunks
    def backlinks(self, path: str, limit: int = 20) -> list[str]
    def unresolved_links(self, limit: int = 20) -> list[Gap]
    def orphans(self, limit: int = 20) -> list[str]
    def notes_by_tag(self, tag: str, limit: int = 20) -> list[str]

class GraphTools:
    def __init__(self, query: GraphQuery, communities: CommunityStore, disclosure: Disclosure): ...
    def shortest_path(self, a: str, b: str, max_hops: int = 6) -> list[str]
    def community_of(self, note: str) -> CommunityView                        # id, size, members, summary|None
    def community_summaries(self, top_k: int = 5) -> list[CommunityView]     # largest first
```

- **Validation (REQ-70).** The checks run before any port is called:
  - a mode outside `vector`, `local` and `global`;
  - a limit or `top_k` outside 1 – 50;
  - an empty `q`;
  - a path that is not in the index.

  Each raises `ToolInputError(arg, reason)`.
- **Text comes from the index, never from the filesystem.** `get_note` rebuilds a note from its stored chunks
  (`GraphQuery.chunks`), and a heading filters the chunks.
  - Excluded and `private` notes are never indexed (REQ-16), so the server cannot read them, even by path.
  - REQ-01 also holds trivially: the MCP service has no vault path.
- **Disclosure (REQ-71, REQ-72).** One object holds the two rules, and every result passes through it.
  - `allows_text`: `VAULT_CLOUD_CONSENT`. Without consent, `text` and community `summary` are `None`.
  - `visible(path)`: `VaultPolicy.is_indexable(path)` and the note is in the index.
    - It filters every path in every result: hits, backlinks, orphans, path steps, members and gap sources.
    - A gap whose target is excluded is never stored (the indexer keeps those links as properties), so
      `unresolved_links` needs no extra rule. Its sources are filtered anyway.
  - A path that fails `visible` as input gives `ToolInputError("path", "no such note")`, the same error as a
    missing note (REQ-72).
- **`search_notes` in `global` mode** calls the gateway through `VaultAwareLLM`, as the agents do. Without consent
  it is routed to the local alias, so no text leaves the machine even inside the tool.
- **Errors (REQ-73).**
  - The Neo4j adapters catch the driver's `ServiceUnavailable` and raise a new port error,
    `researchcore.ports.StoreUnavailable("neo4j")`. The core cannot import the driver.
  - The embedder raises `StoreUnavailable("embedder")` when its model cannot load.
  - The tools turn `StoreUnavailable` into `ServiceUnavailable(service)`, and a gateway that is down into
    `ServiceUnavailable("gateway")`.

**New port method:** `GraphQuery.notes_by_tag(tag, limit) -> list[str]`. In Neo4j it runs
`MATCH (n:Note)-[:TAGGED]->(:Tag {name: $tag})`, with nested tags (`tag/…`) included and ordered by path. The fake
gets the same method.

## 3. MCP adapter (`services/mcp`, package `mcp_servers`)

- **SDK.** The official Python MCP SDK (`mcp`, `mcp.server.fastmcp.FastMCP`), pinned at the version current when
  T3 is implemented. Its API is checked then (PLAN "verify when implementing").
- **Two servers.** `vault_server(tools) -> FastMCP` and `graph_server(tools) -> FastMCP`, each with one decorated
  function per tool.
  - The input schemas come from the type hints and `Annotated[int, Field(ge=1, le=50)]`.
  - Each server is a pure function of its tools, so it can be tested in memory.
- **Errors.**
  - `ToolInputError` and `ServiceUnavailable` become MCP tool errors (`isError: true`) with a one-line message.
  - Any other exception becomes `internal error` with no traceback (REQ-70). The server keeps serving.
- **`python -m mcp_servers vault|graph`.**
  - Reads `.env`, builds the ports once (e5 loads on the first `search_notes`, not at start), and runs over stdio.
  - Logs go to stderr only, because stdout is the protocol channel.
- **Import contracts.** `mcp` joins the frameworks the core may not import. `services/mcp` may import the core
  and the adapters.
- **Claude Code example.** The README shows a `.mcp.json` snippet with `uv run --directory <repo> python -m
  mcp_servers vault`.

## 4. Demo (ADR-036)

- **`demo/vault/`:** 30–50 English notes on retrieval-augmented generation (REQ-74). They are written for the repo
  and are public.
  - Folders by theme, frontmatter and tags, wikilinks with headings, aliases and embeds.
  - Planted cases, each named in `demo/README.md`:
    - `_private/` (excluded through `.env.demo`'s `VAULT_EXCLUDE`) and one note tagged `private`;
    - an orphan;
    - a link to a note that does not exist;
    - two related notes with no link between them;
    - a note with a claim a well-known page contradicts. Today's example: "BM25 needs a GPU to be fast" is false.
- **`.env.demo`** (committed; it holds no secrets):
  - `VAULT_PATH=demo/vault`, `NEO4J_URI=bolt://localhost:7688` with the test credentials;
  - `RESEARCH_OUTPUT_DIR=99 - Research Agent`, `VAULT_EXCLUDE=.obsidian,_private`;
  - `CHECKPOINTER_DSN` pointing at the same Postgres with `options=-csearch_path=demo`.
  - `LLM_GATEWAY_KEY` and the other secrets come from `.env`; `.env.demo` overrides only what it sets.
- **Isolation.**
  - **Neo4j:** the demo index lives in `neo4j-test`. Running the integration tests wipes it, as decided at the
    spec gate.
  - **Postgres:** demo threads are checkpointed in schema `demo`, so `python -m agents resume` with the normal
    `.env` cannot find them. It never resumes a demo thread with the real vault as its output folder.
  - **Resume:** demo threads are resumed with `python scripts/demo.py resume <id>`.
- **`scripts/demo.py`** has `main(argv, env, run_ingest, run_agents) -> int`:
  1. Merge `.env.demo` over `.env`.
  2. Guards (REQ-76): exit 2 with a message before any I/O if the Neo4j port is 7687, or if the URI equals the
     `NEO4J_URI` of `.env`, or if `VAULT_PATH` does not resolve to `<repo>/demo/vault`.
  3. Wipe the demo index: `MATCH (n) DETACH DELETE n`, only after the guards pass.
  4. Create schema `demo` if it is missing.
  5. `ingest.main(["full"], env)`, then `ingest.main(["communities"], env)`.
  6. `agents.main(["ask", Q1, "--no-prompt"], env)` and `agents.main(["research", Q2, "--no-prompt"], env)`.
  7. Print both thread ids and `python scripts/demo.py resume <id>` (REQ-75).
- **Makefile:** `make demo` runs `docker compose --profile test up -d neo4j-test`, then `uv run python scripts/demo.py`.

## 5. Evaluation summary and README (REQ-77)

- **`python -m evaluation summary`.** For each mode (`vector`, `local`, `global`), it reads the latest scored run
  in `EVAL_HOME`. It writes `docs/results/eval-summary.json` with:
  - date and snapshot id, question count;
  - per mode and per question type: accuracy, citation precision, `insufficient` rate, the paired difference
    against B0 and its confidence interval.

  The file holds only aggregate numbers. A test checks that no string field in it is longer than 64 characters
  and that it holds no question or note text.
- **README (English)** follows PLAN §12, cut to what the MVP has:
  - TL;DR and a results table, generated from the JSON;
  - the problem; the concepts; the architecture as a Mermaid diagram; the key ADRs;
  - the two modes, with the real `deep-research` note as the example;
  - MCP setup; the demo; "run it on your own vault";
  - limitations; what comes after the MVP.
- **`scripts/readme_table.py`** writes the table between `<!-- eval:start -->` and `<!-- eval:end -->`.
  `test_req_77_*` checks two things: the table matches the JSON, and every relative link and image resolves.

## 6. Screenshots (ADR-037)

- **`scripts/render_terminal.py`** turns a real run transcript (`--from` a text file) into an SVG.
  - It uses `rich` (`Console(record=True).export_svg`), which is added as a dev dependency.
  - **Why SVG, not PNG:** GitHub renders SVG in a README, the text stays crisp and searchable, and nothing needs a
    headless browser. This is a change from "PNG" in the gate decision, to confirm at this gate.
- **Terminal images:** the `research` preview with the three sections, the `pending` and `resume` flow, and
  `make demo` ending with the thread ids.
- **Neo4j Browser image:** a picture of the demo graph, taken in the built-in browser and saved as PNG.
- **Obsidian images:** taken by the user (the written note and the graph view), saved in `docs/images/`.

## 7. Seams under test (TDD; to confirm at the design gate)

| Seam | Catches | Misses |
|---|---|---|
| `VaultTools` / `GraphTools` over fakes (`FakeGraphQuery`, `FakeVectorStore`, a fake `CommunityStore`, fixed `Disclosure`) | validation, privacy (text, paths, the same error for hidden and missing), shapes, caps | Cypher, the MCP wire |
| The MCP servers through the SDK's in-memory client session (`create_connected_server_and_client_session`) | tool list and schemas, tool errors with no traceback, the server serving after an error | real stdio, real Neo4j |
| `Neo4jGraphQuery.notes_by_tag` against `neo4j-test` (integration) | the Cypher and nested tags | — |
| `scripts/demo.py main(argv, env, run_ingest, run_agents)` with recording fakes | the guards before any I/O, the order of steps, the printed ids and resume commands | the real index and the real model |
| The demo vault through the real parser and resolver (unit) | 30–50 notes, the planted cases, every other link resolves | content quality |
| `evaluation summary` over fake result files; the README test over the real README and JSON | aggregation, no text in the JSON, the table matching it, links resolving | the numbers themselves (they come from the real runs) |

One smoke test runs `python -m mcp_servers vault` as a real stdio subprocess against `neo4j-test`, calling
`orphans` and `search_notes` (integration).

## 8. Tasks preview

| Task | Content | REQ |
|---|---|---|
| T1 | `researchcore/tools`: `Disclosure`, `VaultTools`, `GraphTools`, errors; `GraphQuery.notes_by_tag` in the port and the fake | 69 – 73 |
| T2 | `Neo4jGraphQuery.notes_by_tag` and `StoreUnavailable` in the Neo4j adapters (integration) | 72, 73 |
| T3 | `services/mcp`: two FastMCP servers, `python -m mcp_servers`, contract tests, the import contract | 68, 70, 73 |
| T4 | `demo/vault` (30–50 notes) and `demo/README.md`, plus its structure test | 74 |
| T5 | `.env.demo`, `scripts/demo.py` (guards, schema `demo`, resume), `make demo` | 75, 76 |
| T6 | `python -m evaluation summary`, then the real eval runs. **User first:** the 10% review of the 30 questions | 77 |
| T7 | `scripts/render_terminal.py` and the screenshots (terminal, Neo4j Browser; Obsidian by the user) | — |
| T8 | README rewrite, `scripts/readme_table.py`, the README test | 77 |
| T9 | Integration: MCP over stdio on `neo4j-test`, then a real `make demo` | 68, 75 |

## 9. New decisions
- **ADR-035:** the MCP tool logic (validation, disclosure, shapes) lives in `researchcore/tools`. `services/mcp` is
  a thin FastMCP adapter; the core never imports `mcp`.
- **ADR-036:** the demo runs on `neo4j-test` (7688) and the Postgres schema `demo`. `scripts/demo.py` refuses the
  main index, and demo threads resume only through it.
- **ADR-037:** terminal screenshots are SVG rendered with `rich` from real transcripts.
