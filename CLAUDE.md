# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Read `AGENTS.md` first** — it is the binding convention contract (hard rules on vault read-only access, no Tavily,
cloud consent, `llm-gateway`, SDD phases, test naming, diff size, and never committing/pushing unless asked).
`PLAN.md` (Spanish) is the full design; section numbers (`PLAN §x`) and ADR ids are referenced throughout the code.

## Commands

uv workspace, Python 3.12. The Makefile wraps everything (`make help`):

```bash
uv sync --all-packages --dev          # make setup
uv run pytest -q                      # make test — run from the repo root (tests read .harness/ by relative path)
uv run pytest packages/researchcore/tests/test_vault.py::test_name -q   # single test
uv run lint-imports                   # hexagonal import contracts
uv run ruff check .                   # make lint (also runs lint-imports; CI runs ruff, lint-imports, pytest)
uv run ruff format .                  # make fmt
uv run pytest -q --cov                # unit + contract tests with the 80% coverage gate (what CI runs)
uv run pytest -m integration -q       # needs neo4j-test (port 7688, wiped by every test) + postgres; SearXNG optional (its test skips); downloads e5 once
python scripts/doctor.py              # make doctor — prerequisite check
uv run python -m ingest full|watch|report   # make index|watch|report — index the vault, keep it fresh, list gaps
uv run python -m evaluation snapshot|hidden-links|index|generate|review|run|communities|summary   # make eval-* / eval
uv run python -m agents ask|research|resume   # make ask|research Q="..." — approval happens in the terminal
uv run python -m mcp_servers vault|graph      # read-only MCP servers over stdio
python scripts/demo.py [resume]              # make demo — demo/vault in neo4j-test, one ask + one research
docker compose --profile core up -d   # make up PROFILE=core|full — Neo4j, Postgres, Redis, SearXNG, llm-gateway
```

`make audit` is a placeholder that fails until a later milestone (PLAN §13). Ruff line length is 110.
Default `pytest` runs skip `integration` tests (they need Docker), so a plain run stays fast and offline.

## Current state (MVP closed, 2026-12-02)

GRA-001 – GRA-006 are archived in `.harness/tasks.json` (specs copied to `.harness/memory/sessions/`); no task is
in progress. Built: indexing (`ingest`), evaluation B0/B2/B3 (`evaluation`), the `ask` and `deep-research` agents
(`agents`), read-only MCP servers (`services/mcp`, package `mcp_servers`) and `make demo`. `services/api` is still a
placeholder. Real results: `docs/results/eval-summary.json` and the README table. Open after the MVP (see
`.harness/specs/mvp-presentation/review.md`): rerun the evals with `gemma-4-31b-it` and a separate judge, F7 (B3
abstains), F8 (`comparison-011`). `eval/snapshot/` holds real note paths and stays out of git.

Gotcha: `GatewayLLM` retries 429/502/504 after `LLM_GATEWAY_RETRY_DELAYS` (default `30,60,120` s). Anything run
against the gateway mock sets it to `""`, since the mock never returns structured output and every call would wait
210 s.

## Architecture (hexagonal, ADR-012 / `docs/adr/0002-hexagonal-core.md`)

- **`packages/researchcore`** — the core: domain modules plus `ports.py` (`typing.Protocol`s). No I/O, no
  frameworks, depends only on pydantic/pyyaml. `lint-imports` (config in root `pyproject.toml`) fails CI if it
  imports `researchadapters` or a driver/framework (neo4j, qdrant_client, httpx, fastapi, langgraph, mcp, ...).
- **`packages/researchadapters`** — implementations of the ports, shared by all services (`fs_vault.FsVault`
  implements `VaultReader`; `neo4j_graph` holds the Cypher).
- **`services/*`** — driving adapters and composition roots: they wire adapters into the core. LangGraph is used
  directly in `services/agents`; don't wrap it in a port.
- Add a port only in the milestone that first needs it (the planned list is in `ports.py`'s docstring), with a
  fake for tests and a real adapter in `researchadapters`.

Key modules:
- `researchcore/research/contracts.py` — Pydantic models shared by every agent: `ResearchState` flows through the
  graph; every claim in a `ResearchNote` must cite `Evidence` (with `content_hash` + `locator`, web evidence
  flagged `untrusted`). `body=None` means "insufficient evidence". `suggested_edits` are proposals, never applied.
- `researchcore/research/leader.py` — `next_step(state)` is the deterministic router of the runtime research loop
  (planner → fact_auditor → re-plan while open high-severity findings and `iteration < max_iterations` →
  synthesis → human approval → writer). Routing must stay pure state inspection, never an LLM call.
- `researchcore/vault/` — pure Obsidian parser (frontmatter, wikilinks/embeds with heading/alias, tags, headings;
  code blocks stripped first) and `LinkResolver` (exact vault path, then case-insensitive basename, like
  Obsidian). This feeds the deterministic structural graph layer (ADR-001: never LLM-extracted).
- `researchcore/graph/schema.py` — node keys and structural relationships. Their Cypher form
  (`constraints_cypher()`, mirrored in `infra/neo4j/constraints.cypher`) and `is_read_only()`, the first guard
  for Text2Cypher (no write clauses, must contain `LIMIT`), live in `researchadapters/neo4j_graph.py`.

Two distinct "leaders" exist: the runtime `leader.py` above, and the SDD harness Leader role
(`.harness/agents/leader.md`) that advances development phases. Both are deterministic by rule.

## SDD harness (`.harness/`)

- `tasks.json` — phase state machine (`phase_dag`, `human_gates`, `active`); validated by `tests/test_harness.py`.
- `specs/<feature>/requirements.md` — EARS requirements as `### REQ-xx <pattern>` headings; ids must be unique
  (tested). Each REQ maps to a test named `test_req_<id>_*` and must appear in that feature's `review.md`.
- `agents/*.md` — role contracts (leader, spec-author, implementer, reviewer); `skills/sdd-workflow/SKILL.md` —
  what each phase needs/produces. If an input artifact is missing, return `status: blocked`; never advance a phase
  yourself or skip a human gate.
- `memory/decisions.json` — ADRs; `memory/supervision-guide.md` — red flags (e.g. editing `requirements.md`
  during `apply`, any write path outside `RESEARCH_OUTPUT_DIR`).
