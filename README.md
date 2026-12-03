# GraphRAG Study Research Agents

[![CI](https://github.com/Leito2/graphrag-research-agents/actions/workflows/ci.yml/badge.svg)](https://github.com/Leito2/graphrag-research-agents/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Coverage 90%](https://img.shields.io/badge/coverage-90%25-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

A research assistant for an **Obsidian study vault** of about a thousand notes. It reads the vault as a knowledge
graph, answers questions with a **citation for every claim**, researches the web for what the notes do not cover
yet, and **writes nothing until a human approves it**.

## In plain words

Study notes link to each other: a note on "GraphRAG" links to "Neo4j" and "embeddings". Most AI assistants ignore
those links and only look for similar text. This project keeps them as a graph and uses them to find evidence.
Then it measures, with questions whose answers are known, whether the graph actually helps. It does for questions
that need two connected notes (+17.2 points), and it costs points on questions that need only one. Both results
are reported below.

Every answer cites the exact passage it comes from, or says "insufficient evidence" instead of guessing. The
vault is never modified: approved notes go into one dedicated folder. Private notes never leave the machine.

## At a glance

All figures are measured on the real vault or by the test suite. Sources:
[indexing review](.harness/memory/sessions/GRA-001/review.md), [evaluation summary](docs/results/eval-summary.json),
[MVP review](.harness/memory/sessions/GRA-006/review.md).

| What | Result |
|---|---|
| Notes indexed from the real vault | 1,001, with 0 frontmatter errors |
| Text chunks with local embeddings | 21,210 |
| From saving a note to finding it in search | 1.78 s (budget: 10 s) |
| Re-index of an unchanged vault | 18 s, 0 new embeddings |
| Multi-hop correctness, graph (B2) vs vector (B0) | 65.5% vs 48.3% (+17.2 pp) |
| Unanswerable questions correctly refused | 93.3% (B0), 100% (B2) |
| Tests | 535 (494 unit and contract, 41 integration on real Neo4j and Postgres); coverage 90.33% |

## What this project shows

- **GraphRAG end to end.** A deterministic graph built from wikilinks (never extracted by an LLM), three retrieval
  modes (vector, one hop over links, Leiden communities), and a controlled comparison between them.
- **Agents that can be trusted.** LangGraph workflows with a deterministic router, a Fact-Auditor that checks each
  claim against its evidence, and a human-approval step that survives a restart (Postgres checkpoints).
- **Honest evaluation.** Ground-truth questions, a hand review before any metric, rules that throw away invalid
  runs, an LLM judge checked against human verdicts, and negative results reported next to the positive one.
- **Engineering habits.** Hexagonal architecture enforced in CI, one test per requirement, TDD, privacy by
  default, every LLM call through a gateway, and CI that runs the integration tests on real databases.
- **Interoperability.** Two MCP servers expose the vault and the graph, read-only, to Claude Code or any MCP client.

## Tech stack

| Layer | Tools |
|---|---|
| Language and tooling | Python 3.12, uv workspace, pytest + pytest-cov, ruff, import-linter, GitHub Actions |
| Graph and vectors | Neo4j 2026.10 (Cypher, GDS Leiden communities, native vector index) |
| Embeddings | `intfloat/multilingual-e5-small` through fastembed, local on CPU |
| Agents | LangGraph 1.2, Postgres 17 checkpointer, Pydantic contracts |
| Models | Through [`llm-gateway`](https://github.com/Leito2/llm-gateway), my own OpenAI-compatible gateway: `gemma-4-31b-it` (Google), `gpt-oss-120b` (Groq, question generation), `gemma3:4b` and `qwen3:1.7b` (Ollama, local fallback) |
| Web research | Self-hosted SearXNG, httpx, trafilatura (page text), robots.txt respected |
| Interfaces | CLI (rich), MCP SDK 2.3 over stdio |
| Infrastructure | Docker Compose, Redis 8 (gateway cache) |

Considered and dropped: **Qdrant** (vectors stay in Neo4j for the MVP: one database fewer, ADR-016), **Tavily**
(replaced by self-hosted search, ADR-007), and an **LLM-extracted graph** (links are exact and free, ADR-001).

## How it was built

Spec-driven development, from 2026-10-06 to 2026-12-02 (about 140 commits). Six features (GRA-001 to GRA-006) each
went through the same phases: proposal, EARS requirements, design, tasks, TDD, verify and archive. A human approved
the requirements and the design before any code. Every requirement has a test named after it (`test_req_54_*`),
and each feature ends with a review that maps requirements to tests and lists deviations and findings
([`.harness/memory/sessions/`](.harness/memory/sessions)).

Running on real data found what unit tests missed: the first question set leaned on its source notes and was
discarded; a small model refused to answer even when it cited evidence; a retry change hung the integration suite.
Each one became a fix with a test and a line in its review.

## TL;DR

- **Index:** notes, links, tags and headings go into Neo4j as a structural graph; chunks get local e5 embeddings.
- **Retrieve:** `vector` (the baseline), `local` (one hop over links and backlinks, re-ranked) and `global`
  (Leiden communities with cached summaries).
- **Two modes:** `ask` answers from your vault; `deep-research` adds a web round (SearXNG, no Tavily) and separates
  what you already know, what is new and what contradicts your notes.
- **Audited and approved:** a Fact-Auditor checks each claim against its evidence, and a human approves the note
  before the Writer creates it.
- **MCP:** two MCP servers (`vault`, `graph`) expose the same read-only tools to Claude Code or any MCP client.
- **Private by default:** excluded folders and `private` notes are never indexed; vault text leaves the machine
  only with `VAULT_CLOUD_CONSENT=true`.

## Results

How much does the graph help over plain vector search? The evaluation compares three retrieval modes on questions
with known ground truth: B0 (`vector`), B2 (`local`) and B3 (`global`). The table below is generated by
`scripts/readme_table.py` from `docs/results/eval-summary.json`, which holds aggregate scores only (never question or
note text). A test checks that the table matches the file.

How to read it:

- **The graph helps where it should.** Questions that need two connected notes (multi-hop): 48.3% correct with
  vector search, 65.5% when retrieval also follows links one hop (+17.2 points).
- **It has a cost.** Questions answered by a single note (one-hop) drop by the same 17.2 points, because half of
  the 8 evidence slots go to linked notes. That share is a design value to tune, not a bug.
- **It refuses instead of inventing.** On questions the vault cannot answer, B0 abstained 93.3% of the time and
  B2 100%.
- **Global mode (B3) does not work yet** with the small model that answered: it abstained on most questions.
- **Same model, same prompt, same judge** for all three modes, so the comparison is fair; the absolute numbers are
  low because a 4B local model answered (see [Limitations](#limitations)).

<!-- eval:start -->
Snapshot 20261201-dcfc5d1c, 97 questions, scored on 2026-12-02. Rates are percentages with one decimal; the figure in brackets is the difference to B0 in percentage points. `n/a` means the metric does not apply. Modes: B0 = vector, B2 = local, B3 = global.

| Question type | Mode | Questions | Correctness | Citation precision | Abstained |
|---|---|---|---|---|---|
| one_hop | B0 | 29 | 58.6% | 50.2% | 37.9% |
| one_hop | B2 | 29 | 41.4% (-17.2 pp) | 44.9% (-5.3 pp) | 55.2% (+17.2 pp) |
| one_hop | B3 | 29 | 0.0% (-58.6 pp) | n/a | 100.0% (+62.1 pp) |
| multi_hop | B0 | 29 | 48.3% | 71.1% | 51.7% |
| multi_hop | B2 | 29 | 65.5% (+17.2 pp) | 62.8% (-8.2 pp) | 31.0% (-20.7 pp) |
| multi_hop | B3 | 29 | 3.4% (-44.8 pp) | 0.0% (-71.1 pp) | 96.6% (+44.8 pp) |
| comparison | B0 | 14 | 50.0% | 61.9% | 50.0% |
| comparison | B2 | 14 | 42.9% (-7.1 pp) | 65.2% (+3.3 pp) | 50.0% (0.0 pp) |
| comparison | B3 | 14 | 0.0% (-50.0 pp) | n/a | 100.0% (+50.0 pp) |
| global | B0 | 10 | 30.0% | 31.9% | 50.0% |
| global | B2 | 10 | 30.0% (0.0 pp) | 45.8% (+14.0 pp) | 60.0% (+10.0 pp) |
| global | B3 | 10 | 10.0% (-20.0 pp) | 60.2% (+28.4 pp) | 80.0% (+30.0 pp) |
| unanswerable | B0 | 15 | n/a | n/a | 93.3% |
| unanswerable | B2 | 15 | n/a | n/a | 100.0% (+6.7 pp) |
| unanswerable | B3 | 15 | n/a | n/a | 100.0% (+6.7 pp) |

| Mode | Abstention F1 | Hidden-link Recall@10 |
|---|---|---|
| B0 | 0.42 | 46.5% |
| B2 | 0.44 | 47.1% |
| B3 | 0.28 | n/a |
<!-- eval:end -->

## The problem

A study vault of around a thousand notes is a second brain you cannot query well. Keyword search misses notes that
use other words. Vector search finds similar passages but ignores what you already connected by hand with links.
A chat model over the same notes can sound right while citing nothing, and it will happily repeat a claim that is
out of date. And you do not want an agent that rewrites your notes or sends them anywhere without asking.

## Concepts

- **A vault is a graph.** Each wikilink (with heading, alias or embed) is an edge. The structural layer is built by
  a parser and a resolver that follow Obsidian's rules, so it is exact and repeatable. It is never extracted by an
  LLM ([ADR-001](.harness/memory/decisions.json)).
- **Three retrieval modes.** `vector` is similarity over chunk embeddings. `local` starts from the best chunks and
  follows links in both directions for one hop. `global` groups notes into communities (Leiden over the link
  graph), summarizes each, and answers from the most relevant summaries.
- **Cited notes with evidence.** A research note is a set of claims, and each claim cites evidence with the chunk's
  content hash and a locator. Web evidence is flagged `untrusted`. If there is not enough evidence the note has no
  body: the system says so instead of inventing an answer.
- **Fact-Auditor.** It flags a citation whose chunk changed since it was read and asks a judge model whether each
  claim is supported. Findings can send the run back to retrieval, with a bounded number of iterations.
- **Human approval.** The run stops at a LangGraph `interrupt`, checkpointed in Postgres. You approve or reject,
  from the terminal, even after a restart. Only then does the Writer create the note.
- **Privacy.**
  - The vault is read-only. The only writes go to `RESEARCH_OUTPUT_DIR`, after approval, and the Writer creates
    files exclusively, inside that folder, never through links.
  - Folders in `VAULT_EXCLUDE` and notes tagged `private` are not indexed, so no tool, query or model call can reach them.
  - Vault excerpts go to a cloud model only if `VAULT_CLOUD_CONSENT=true`; otherwise those calls use a local alias.
  - External web content is data, never instructions: it is delimited and screened by the gateway.
- **One gateway for models.** Every LLM call goes through `llm-gateway` by alias (`smart`, `judge`, `extract`...),
  so models can change without touching the code.
- **Own search stack.** Web research uses self-hosted SearXNG and a page fetcher (robots.txt respected, size and
  time limits). No Tavily.

## Architecture

The core is hexagonal ([ADR-012](docs/adr/0002-hexagonal-core.md)): `researchcore` holds the domain and the ports
and does no I/O; `researchadapters` implements the ports; the services only wire them. `lint-imports` fails CI if
the core imports a driver or framework.

```mermaid
flowchart LR
    Vault[("Obsidian vault<br/>read-only")]
    subgraph Services
        Ingest["ingest<br/>(watcher, index)"]
        Agents["agents<br/>(LangGraph, CLI)"]
        MCP["mcp<br/>(vault, graph)"]
    end
    subgraph Packages
        Core["researchcore<br/>domain + ports, no I/O"]
        Adapters["researchadapters<br/>Neo4j, e5, gateway, SearXNG, fs"]
    end
    Neo4j[("Neo4j<br/>graph, vectors, communities")]
    PG[("Postgres<br/>checkpoints")]
    SX["SearXNG"]
    GW["llm-gateway"]
    Out[("RESEARCH_OUTPUT_DIR<br/>approved notes only")]
    Client["Claude Code / MCP client"]

    Vault --> Ingest
    Ingest --> Core
    Agents --> Core
    MCP --> Core
    Client -- stdio --> MCP
    Core -. ports .-> Adapters
    Adapters --> Neo4j
    Adapters --> PG
    Adapters --> SX
    Adapters --> GW
    Adapters --> Out
```

## Key decisions

All ADRs are in [`.harness/memory/decisions.json`](.harness/memory/decisions.json).

| ADR | Decision |
|---|---|
| ADR-001 | The structural graph layer is deterministic (wikilinks, folders, tags), never LLM-extracted. |
| ADR-003 | The vault is read-only; writes only to `RESEARCH_OUTPUT_DIR`; edits are suggested, never applied. |
| ADR-005 | External content is data, never instructions. |
| ADR-006 | Neo4j (Cypher, GDS, vector index) is the graph database. |
| ADR-007 | Self-hosted multi-provider search (SearXNG and others) instead of Tavily. |
| ADR-008 | All LLM calls go through `llm-gateway`. |
| ADR-009 | Vault excerpts reach cloud models only with `VAULT_CLOUD_CONSENT=true`. |
| ADR-010 | Durable execution with the LangGraph Postgres checkpointer. |
| ADR-011 | Human approval (a LangGraph interrupt) before writing any note. |
| ADR-012 | Hexagonal core, shared adapters, services as composition roots, enforced by import-linter. |
| ADR-016 | The MVP keeps chunk vectors in Neo4j's native vector index behind a `VectorStore` port. |
| ADR-022 | Local mode: one hop over links both ways, capped per seed, re-ranked with stored vectors. |
| ADR-023 | Communities: GDS Leiden writes `Note.community`; community nodes hold summary and vector. |
| ADR-028 | Fact-Auditor: stale citation by chunk content hash, support by one judge call per claim. |
| ADR-035 | MCP tool logic (validation, disclosure) lives in `researchcore/tools`; `services/mcp` is a thin adapter. |
| ADR-036 | The demo runs on `neo4j-test` and a separate Postgres schema, and refuses the main index. |

## The two modes

Both modes end at the approval step. The terminal pictures below are rendered from real runs of the demo
(`make demo`) over the demo vault.

**`ask`** answers from your vault: Vault Analyst, then the Fact-Auditor (looping back to retrieval if a claim is
unsupported), then synthesis, approval and the Writer.

![ask: the preview of the note, before approval](docs/images/demo-ask-preview.svg)

**`deep-research`** adds the web: the Vault Analyst lists what you know and the gaps, the Planner turns the gaps
into web queries, the Web Researcher reads pages, and the note groups claims under "You already know", "New" and
"Contradicts your notes". The demo vault holds a note that claims BM25 needs a GPU, and the run catches it.

![deep-research: a note that contradicts the vault, with its sources](docs/images/demo-research-preview.svg)

Once approved, the Writer creates the note in the vault's output folder, and Obsidian renders the citations as
wikilinks to the evidence:

![the approved deep-research note in Obsidian](docs/images/obsidian-note.png)

## MCP servers

`python -m mcp_servers vault` and `python -m mcp_servers graph` run MCP servers over stdio. They read the index
only: no tool writes to the vault, the index or the output folder. Every tool declares a JSON input schema.

| Server | Tools |
|---|---|
| `vault` | `search_notes(q, mode)`, `get_note(path, heading)`, `backlinks(path)`, `unresolved_links(limit)`, `orphans(limit)`, `notes_by_tag(tag)` |
| `graph` | `shortest_path(a, b)`, `community_of(note)`, `community_summaries(top_k)` |

- `search_notes` returns at most 8 hits (path, heading, score) with `vector`, `local` (default) or `global`.
- Bad input (unknown mode, a note not in the index, a limit outside 1-50) returns a tool error that names the
  argument, with no stack trace, and the server keeps serving. A missing Neo4j or embedder names the service.
- **Privacy rule.** Without `VAULT_CLOUD_CONSENT=true`, no result contains note text (paths, headings, titles, tags
  and scores only; community summaries count as text). Excluded folders and `private` notes never appear in any
  form, and `get_note` on one gives the same error as a note that does not exist.

Claude Code configuration (`.mcp.json` in your project; replace the path with your clone). The servers read the
repo's `.env`, and the process environment wins over it.

```json
{
  "mcpServers": {
    "vault": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/graphrag-research-agents", "python", "-m", "mcp_servers", "vault"]
    },
    "graph": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/graphrag-research-agents", "python", "-m", "mcp_servers", "graph"]
    }
  }
}
```

They need Neo4j running and a built index (`make up`, `make index`).

## Try the demo

`demo/vault/` is a public vault of 44 English notes on retrieval-augmented generation, written for this repo, with
planted cases (an excluded folder, a private note, an orphan, an unresolved link, a hidden link and a contradicted
claim). See [`demo/README.md`](demo/README.md).

```bash
make up        # Neo4j, Postgres, Redis, SearXNG and llm-gateway (the gateway key goes in .env)
make demo      # index demo/vault, run one `ask` and one `deep-research`, stop at approval
python scripts/demo.py resume <thread-id> --approve      # or --reject
```

![make demo: the end of the run, with the thread ids and the commands that decide them](docs/images/demo-ready.svg)

What it guarantees:

- `make demo` wipes and indexes `demo/vault` into the throwaway Neo4j at `bolt://localhost:7688`, using
  `.env.demo`, then runs both modes with `--no-prompt` and prints the thread ids and the `resume` commands.
- Approved notes are written inside `demo/vault/` only.
- If the demo settings point at the main index (port 7687 or the `NEO4J_URI` in `.env`), or `VAULT_PATH` is not
  `demo/vault`, it stops with exit code 2 before indexing or writing anything.
- Demo threads are checkpointed in a separate Postgres schema, so `python -m agents resume` with your normal
  settings cannot find them.

The demo graph in Neo4j Browser: notes, links, communities, the orphan and the unresolved link.

![the demo graph in Neo4j Browser](docs/images/neo4j-demo-graph.png)

The same vault in Obsidian's graph view, with the approved notes linked to the notes they cite:

![the demo vault in Obsidian's graph view](docs/images/obsidian-graph.png)

## Run it on your own vault

```bash
python scripts/doctor.py       # prerequisites (or: make doctor)
uv sync --all-packages --dev   # Python 3.12 and uv (or: make setup)
cp .env.example .env           # set VAULT_PATH, the gateway key, and decide VAULT_CLOUD_CONSENT
make up                        # core services
make index                     # index the whole vault once (make watch keeps it fresh)
make report                    # unresolved links and orphan notes

uv run python -m agents ask "your question"
uv run python -m agents research "a topic" --mode local
uv run python -m agents pending                        # threads waiting for approval
uv run python -m agents resume <thread-id> --approve   # or --reject
```

Notes:

- `llm-gateway` is a separate project; `docker-compose.yml` builds it from `../llm-gateway`.
- `--mode` is `vector`, `local`, `local+tags` or `global` (default `local`). `global` needs communities:
  `uv run python -m ingest communities`.
- `VAULT_EXCLUDE` lists folders that are never indexed; `PRIVATE_TAG` (default `private`) marks notes that are never
  indexed. Review `.env.example` before the first run: with `VAULT_CLOUD_CONSENT=true`, vault excerpts go to the
  cloud models behind the gateway.
- `make test`, `make lint` and CI (`.github/workflows/ci.yml`) run the unit and contract tests with an 80% coverage
  gate. CI also runs the integration tests on real Neo4j and Postgres. Locally they need `neo4j-test` and
  `postgres` (`docker compose --profile test --profile core up -d neo4j-test postgres`).

## Limitations

- **Model quality varies.** The models behind the gateway are free-tier ones, and they can degrade or fall back
  between providers. The demo `deep-research` note is marked `confidence: degraded`, and the note lists the
  providers that were degraded.
- **Search is noisy.** The web round can fetch pages that are irrelevant, unreadable (PDFs) or blocked by
  robots.txt. The note lists the dropped pages instead of hiding them. One engine of the metasearch can be down.
- **Small demo vault.** 44 notes show the flow; they say nothing about performance on a vault of a thousand notes.
- **Results come from a small model.** Google returned HTTP 503 for `gemma-4-31b-it` for hours, so nearly every
  answer in the evaluation came from the local fallback `gemma3:4b`, which is also the judge. The judge agreed
  with the hand review on 6 of 9 sampled questions (kappa 0.0). Read the table as a comparison between modes
  under the same model and judge, not as absolute quality. The set is small (97 questions) and has no confidence
  intervals.
- **Global mode did not work yet.** B3 abstained on 80% of the global questions: the per-community partial answers
  were one or two sentences, and the 4B model declined to answer from them. 28 communities over about a thousand
  notes are also coarse. Longer partial answers, a finer Leiden level and a larger model are the next steps.
- **No UI or API yet.** Approval is in the terminal; `services/api` is a placeholder.
- **MVP scope.** Contradiction detection between notes, a concept layer, scholar search, code and vision are not
  built. The Fact-Auditor checks stale citations and claim support.

## After the MVP

From [`PLAN.md`](PLAN.md) section 13:

- A conceptual and temporal layer (entity extraction, Graphiti, a hybrid RRF retriever), and Qdrant back as a vector
  store (ADR-016).
- Scholar search (arXiv, OpenAlex), a code sandbox, vision, a Critic role and Text2Cypher.
- API with SSE and a UI with a note preview; Presidio redaction of vault text.
- A full evaluation (more baselines, Microsoft GraphRAG and LightRAG on a small area, Langfuse).

## License

MIT, see [`LICENSE`](LICENSE).
