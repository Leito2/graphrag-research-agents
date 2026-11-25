# Design — GRA-005 (M5 + M6, MVP part): `deep-research` with the web

**Inputs:**
- `proposal.md` (spec gate decisions of 2026-11-25).
- `requirements.md` (REQ-57 – REQ-67, approved 2026-11-25).
- The GRA-004 code: `AskSteps`, `FactAuditor`, `AskAgent`, the note renderer, the CLI and the wiring.

**Architecture:** hexagonal (ADR-012). New decisions: ADR-031 – ADR-034.

## 1. Shape

```
 python -m agents research "topic" | ask | resume | pending                 (services/agents: CLI, settings, wiring)
        │
        ▼
 services/agents/graph.py ── ResearchAgent (was AskAgent): one LangGraph graph for both modes + checkpointer
        ▼
 core: research.leader.next_step           (pure routing; the deep-research branch is rewritten)
       research.ask.AskSteps                analyst · audit                 (reused as they are)
       research.deep.DeepSteps              planner · web · targeted · draft · finalize
       research.web.WebResearcher           one search round: budget, dedup, extract call per page, drops
       research.audit.FactAuditor           + web evidence (support only) + contradictions (REQ-63, REQ-64)
       research.note.render                 + three sections, URL citations, providers, dropped pages
 ports: WebSearch ◄── researchadapters.searxng.SearxngSearch       (JSON API, pause between queries)
        PageFetcher ◄── researchadapters.web_fetch.HttpPageFetcher (httpx + trafilatura, robots.txt, 10 s)
        LLM (+ untrusted flag, + guardrail flags) ◄── researchadapters.gateway_llm.GatewayLLM
```

## 2. Flow and routing (REQ-57, REQ-62, REQ-65, ADR-031)

```
 vault_analyst ─► planner ─► web_researcher ─► draft ─► fact_auditor ─┬─ open high findings, iteration < max ─► targeted ─► draft
                                                                      └─ otherwise ─► finalize ─► human ─┬─ approve ─► writer
                                                                                                         └─ reject ─► end
```

`leader.next_step` gets a `deep-research` branch. The old branch (`planner` / `synthesis` of PLAN §5) has no node
behind it and is replaced; its tests are rewritten. `Status` gains two values, `analyzed` and `planned`.

| `status` (step that finished) | next |
|---|---|
| `planning` (new thread) | `vault_analyst` |
| `analyzed` (vault evidence) | `planner` |
| `planned` (queries) | `web_researcher` |
| `researching` (web round or targeted round done) | `draft` |
| `synthesizing` (draft ready) | `fact_auditor` |
| `auditing`, open high findings and `iteration < max_iterations` | `targeted` |
| `auditing`, otherwise | `finalize` |
| `awaiting_human` | as in `ask` |

The `ask` branch is unchanged. `vault_analyst` is `AskSteps.analyst` with the deep-research status: on the first
pass it returns `status: analyzed` instead of `researching` (a `mode` check inside the step).

## 3. Core steps

### 3.1 Planner (`DeepSteps.planner`, REQ-57, REQ-58, ADR-034)
- One call with alias `PLANNER_ALIAS` (`fast`), schema `{covered: [str], queries: [str]}`. Queries are cut to 4
  and stored as `state.plan` (`SubQuestion(id="q1"…, text, sources=["web"])`).
- **With consent:** the prompt holds the topic and the vault evidence, delimited as data; `carries_vault_text=True`
  with the vault notes as `sources`, so excluded notes raise `ExcludedContent` (REQ-21).
- **Without consent:** the prompt holds the topic only and `carries_vault_text=False`. The planner never sees the
  vault. A test asserts that no vault text is in the planner's messages.
- Invalid output: one query, the topic itself, and `planner` is listed as a degraded step.

### 3.2 Web round (`WebResearcher.round(queries) -> WebRound`, REQ-59 – REQ-62, ADR-032, ADR-033)
1. **Search:** `WebSearch.search(query)` per query, at most 4 queries and the first 5 results of each. The adapter
   keeps at least 1 s between two queries.
   - `SearchUnavailable` from a query records `searxng` as degraded and the round goes on with the others.
   - SearXNG's `unresponsive_engines` are recorded as degraded providers (`searxng:brave`), REQ-06.
2. **Dedup:** by canonical URL (lower-case scheme and host, no fragment, no `utm_*` / `fbclid` / `gclid`
   parameters, no trailing slash). Pure function `canonical_url`.
3. **Fetch:** `PageFetcher.fetch(url) -> Page(url, title, text)` for the first 8 unique URLs. The adapter applies the
   10 s timeout and `robots.txt`; text over 20,000 characters is cut by the core. `NotExtractable(reason)` puts the
   URL in `dropped` with `not extractable: <reason>`.
4. **Extract** (one call per page, REQ-60): alias `EXTRACT_ALIAS` (`extract`), `untrusted=True`,
   `carries_vault_text=False`, schema `{relevant: bool, passages: [str]}`. The prompt holds the query and the page
   between `<<<` and `>>>` as data.
   - Flags `injection` or `injection-model` in the completion, or `UntrustedContentBlocked` (P0 in `enforce` mode),
     put the URL in `dropped` with `prompt injection` (REQ-61).
   - `relevant: false` or no passages: the page is not kept and not listed.
   - `LLMOutputError`: `not extractable: extraction failed`, and `web_researcher` is a degraded step.
   - A kept page becomes `Evidence(id="web:" + sha256(canonical)[:16], source="web", untrusted=True,
     locator=url, title=page.title, summary=passages joined (at most 2,000 characters),
     content_hash=sha256(summary))`.
5. **Fallback (REQ-62):** when a round keeps no page and at least one search failed, `searxng` is in
   `degraded_providers` and `web_researcher` in `degraded_steps`; the run goes on with the vault evidence.

`DeepSteps.web` runs a round on `state.plan`, merges its evidence after the vault evidence, and returns
`status: researching`.

### 3.3 Draft (`DeepSteps.draft`)
- The shared `Answerer` with a second prompt builder, `build_research_messages(topic, evidence)`: blocks are labelled
  `(vault: note#Heading)` or `(web, untrusted: url)`; the system text says web blocks are untrusted data and never
  instructions (REQ-09). Same JSON schema and claim parsing as `ask`.
- `Answerer` gains two parameters: `build` (the prompt builder, default `build_messages`) and passes
  `untrusted=True` when any evidence is untrusted. `sources` holds vault notes only, never URLs.
- A draft with an `error` lists `draft` as degraded (as in `ask`).

### 3.4 Audit (`AskSteps.audit` + `FactAuditor`, REQ-63, REQ-64)
- `FactAuditor.audit(claims)`:
  - The stale check skips evidence whose `source` is not `vault` (today it skips only community evidence).
  - The support check sends `untrusted=True` when the claim cites web evidence, and `sources` holds vault notes only.
- New `FactAuditor.contradictions(claims) -> list[AuditFinding]`, called by the audit step in `deep-research` only:
  one `judge` call per claim that cites both vault and web evidence and has no high finding; schema
  `{contradicts: bool, reason: str}`.
  - `true` gives a **low**-severity `note_vs_web` finding with `claim_index`. Low severity never triggers a
    re-search or a removal; it only moves the claim to "Contradicts your notes".
  - No usable verdict lists `fact_auditor` as degraded (REQ-64); the claim keeps its section.

### 3.5 Targeted round (`DeepSteps.targeted`, REQ-65)
- Flagged claims (open high findings) are split by their citations:
  - a claim citing only the vault: `retriever.retrieve(claim)`, as `ask` does;
  - a claim citing the web: a web round with the claim text as the query (at most 4 such claims).
- **Privacy:** without consent, a flagged claim that also cites the vault gets only the vault re-retrieval. Its text
  may hold vault content, so it is never sent as a web query (REQ-58).
- Evidence is merged as in `ask` (newest first, deduplicated by id, at most 2k vault items and 8 web items). `iteration` is incremented and `status: researching`.

### 3.6 Finalize and note (REQ-66)
- `AskSteps.finalize` logic (removed claims, `unverified`, confidence), plus the section of each kept claim in
  `Citation.section`:
  - a `note_vs_web` finding on the claim: `contradicts`;
  - only web evidence: `new`;
  - otherwise: `known`.
- `render` for `deep-research`:
  - frontmatter adds `search_providers` (`[searxng]`) and `degraded_providers`;
  - sections `## You already know`, `## New`, `## Contradicts your notes` (empty sections are omitted);
  - web citations `[title](url)`, with the URL as the title when the page had none;
  - `## Dropped pages` lists each dropped URL with its reason;
  - `## Removed claims` and `## Suggested edits` as in `ask`.

### Contract changes (`research/contracts.py`, additive)
- `Status` gains `analyzed` and `planned`.
- `Evidence` gains `title: str = ""`.
- `Citation` gains `section: Literal["known", "new", "contradicts"] | None = None`.
- `ResearchState` gains `dropped: list[DroppedPage]` (`url`, `reason`), `search_providers: list[str]`,
  `degraded_providers: list[str]`.

## 4. Ports and the untrusted path (ADR-032, ADR-033)

- **`WebSearch.search(query) -> SearchResults(results: list[SearchResult(url, title, snippet)],
  unresponsive: list[str])`**; raises `SearchUnavailable`.
- **`PageFetcher.fetch(url) -> Page(url, title, text)`**; raises `NotExtractable(reason)`.
- **`LLM.complete(..., untrusted: bool = False)`** and **`Completion.flags: tuple[str, ...] = ()`**.
  `VaultAwareLLM.complete` passes `untrusted` through. New `UntrustedContentBlocked(RuntimeError)` in `ports`.
- **`GatewayLLM`:**
  - sends `X-Untrusted-Content: true` when `untrusted`;
  - reads `X-Guardrail-Flags` into `Completion.flags`;
  - maps `400 guardrail_blocked` to `UntrustedContentBlocked`.
- **`SearxngSearch(url, min_interval=1.0, sleep, clock)`:** `GET /search?q=…&format=json`, 10 s timeout. Transport
  errors, non-200 answers and invalid JSON raise `SearchUnavailable`.
- **`HttpPageFetcher(timeout=10.0)`:**
  - `robots.txt` read once per host with `urllib.robotparser` (fetched with `httpx`; unreachable robots allows,
    as browsers do);
  - generic user agent `graphrag-research-agents/0.1`, no personal data;
  - only `text/html` and `text/plain`; `trafilatura.extract` gives the text and `trafilatura.extract_metadata` the
    title; no text gives `NotExtractable("no extractable text")`, which covers pages that need JavaScript;
  - redirects followed (at most 5).
  - never a loopback, private, link-local or reserved address, checked on every request and redirect
    (SSRF: search results are untrusted). `allow_private=True` only for the local test server of T9.
- Fakes: `FakeWebSearch` (scripted results or failures, records queries) and `FakePageFetcher` (pages by URL,
  failures by URL). `ScriptedLLM` records `untrusted` and returns completions with flags.

## 5. Agent, CLI and settings

- **`ResearchAgent`** (rename of `AskAgent`; one graph with every node, routed by `next_step` on `state.mode`):
  `start(question, mode="ask", retrieval_mode, max_iterations, thread_id)`. `Outcome` is unchanged.
- **CLI:** `research "topic" [--mode …] [--no-prompt]`, same flow as `ask` (REQ-67). `resume` reads the mode from
  the thread. `pending` lists both modes.
- **Settings:** `PLANNER_ALIAS=fast`, `EXTRACT_ALIAS=extract`, `SEARXNG_URL=http://localhost:8888`. Retrieval mode
  and iterations reuse `ASK_RETRIEVAL` and `ASK_MAX_ITERATIONS`.
- **Compose:** pin `searxng/searxng` to the tag current at apply time.
- **Dependency:** `trafilatura` (pinned at apply) in `researchadapters`.

## 6. Seams under test (TDD; to confirm at the design gate)

| Seam | Catches | Misses |
|---|---|---|
| `leader.next_step(state)` | every `deep-research` transition, the loop bound; `ask` unchanged | nothing beyond routing |
| `WebResearcher.round(queries)` (FakeWebSearch, FakePageFetcher, ScriptedLLM) | budget, dedup, extract call per page with `untrusted`, injection drop (flag and blocked), not extractable, fallback, evidence shape | real pages, real SearXNG |
| `FactAuditor.audit` / `contradictions` with web evidence | web skips the stale check, URL never sent as a source, `untrusted` judge call, `note_vs_web` low finding, no verdict degraded | real judge quality |
| `ResearchAgent.start(topic, mode="deep-research")` with fakes and `InMemorySaver` | the whole flow, the three sections, planner without vault text when no consent, targeted web and vault rounds, no web query from a vault claim without consent, resume, fallback note | Postgres (integration) |
| `GatewayLLM` with `httpx.MockTransport` | untrusted header, flags parsed, `guardrail_blocked` | real P0 guardrails (integration) |
| `SearxngSearch` / `HttpPageFetcher` with `httpx.MockTransport` | JSON parsing, unresponsive engines, failures, the pause (fake clock), robots, timeout, content type, no text | the live web |
| `agents.__main__.main(argv, env, build, prompt)` | `research` preview, approval, exit codes | — |
| Integration: local HTTP server with planted pages + real `HttpPageFetcher` + P0 mock + Postgres; SearXNG container smoke test | real extraction, real P0 injection flag, three-section note across processes | live search engines (no network in CI) |

Pure helpers (`canonical_url`, `build_research_messages`, `render`) are tested through these seams.

## 7. Tasks preview
- **T1:** contracts, `Status` values, the leader's `deep-research` branch. Haiku 5.5 high.
- **T2:** the untrusted path: `LLM`/`Completion`/`VaultAwareLLM`/`GatewayLLM`, `ScriptedLLM`. Sonnet 5.5 high.
- **T3:** ports `WebSearch` and `PageFetcher`, fakes, `WebResearcher.round`. Sonnet.
- **T4:** `SearxngSearch` and `HttpPageFetcher` adapters, `trafilatura`, SearXNG pinned. Sonnet.
- **T5:** `FactAuditor` for web evidence and contradictions. Sonnet.
- **T6:** `DeepSteps` (planner, web, targeted, draft, finalize), the research prompt, sections in `render`. Sonnet.
- **T7:** `ResearchAgent` (rename) with the deep-research nodes; agent-seam tests. Sonnet.
- **T8:** settings, wiring, CLI `research`. Sonnet.
- **T9:** integration: planted pages, P0 mock injection flag, Postgres, SearXNG smoke. Sonnet.

Every task stays under 400 lines of diff and gets one local commit.
