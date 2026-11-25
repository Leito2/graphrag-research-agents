# Proposal — GRA-005 (M5 + M6, MVP part): `deep-research` with the web

**Inputs:**
- PLAN §5.1, §5.4, §6 and §13 ("MVP", 2026-11-24).
- GRA-004 (archived): the runtime graph, `ask`, the Fact-Auditor, CLI approval, the Writer, and its spec gate
  decisions 3 and 4 (`httpx` + `trafilatura` behind a port; the untrusted header, with flagged pages dropped).
- System requirements REQ-06 (vault-only fallback), REQ-09 (web content is untrusted data), REQ-12 – REQ-14 and
  REQ-21 in `../graphrag-research-system/requirements.md`.

## Problem
`ask` answers from the vault only. The MVP's second mode researches a topic on the web while taking into account
what the vault already says. The note separates three sections:
- "You already know" (vault);
- "New" (web);
- "Contradicts your notes" (web against vault).

## Scope

1. **Mode `deep-research` in the runtime graph:**
   vault_analyst → planner → web_researcher → draft → fact_auditor ⟲ → finalize → human → writer.
   - The `deep-research` branch of `leader.next_step` is rewritten for this flow and stays pure (REQ-14).
2. **Vault Analyst:** retrieves the topic with the `ask` retriever (`local` by default) and returns vault
   `Evidence`.
3. **Planner** (`fast` alias, structured output):
   - reads the topic and the vault evidence;
   - returns what the vault already covers and up to N web queries for the gaps (see question 3).
4. **Web Researcher**, behind two new ports:
   - `WebSearch.search(query)`: a SearXNG adapter (JSON API). Results are deduplicated by canonical URL.
   - `PageFetcher.fetch(url)`: an `httpx` + `trafilatura` adapter. Pages that need JavaScript or fail are
     recorded as "not extractable".
   - Each page becomes `Evidence(source="web", untrusted=True, locator=url, content_hash=sha256(text))`.
   - Pages are sent to P0 with `X-Untrusted-Content: true`. A page whose call comes back flagged `injection` is
     dropped and recorded in the note (ADR-6, REQ-09).
5. **Draft:** one `smart` call returns claims, each with its citations (vault notes or URLs).
   - The section of a claim follows from its citations: vault only goes to "You already know", web only to "New".
   - "Contradicts your notes" is decided by the auditor (question 4).
6. **Fact-Auditor:** the GRA-004 auditor, extended.
   - Vault evidence: the stale check (content hash) and the support check, as in `ask`.
   - Web evidence: the support check only. There is no index to compare the hash against.
   - A flagged claim gets one targeted retrieval: the vault for vault claims, a new web search for web claims. At
     most `max_iterations = 2`. An unchecked claim is `unverified` (F7).
7. **Vault-only fallback (REQ-06):** if SearXNG fails or returns nothing usable, the run goes on with the vault
   evidence. The note is `degraded` and names the failed provider.
8. **CLI:** `python -m agents research "topic"`, plus the existing `resume` and `pending`.
9. **Writer and note:** the `ask` format, with the three sections and URL citations `[title](url)`.
10. **SearXNG in Compose:** pin the image version (today it is `latest`, marked "pin in M6").
11. **Tests:**
    - A fake web (search and fetch) and ScriptedLLM for the agent seam.
    - Planted cases: a page with an injection attempt (dropped), a page that contradicts a vault note (goes to
      "Contradicts your notes"), and SearXNG down (vault-only, degraded).
    - Integration: SearXNG in Docker, and a local HTTP server serving the planted pages.

## Out of scope
- Crawl4AI (pages that need JavaScript stay "not extractable").
- PyPI, GitHub, arXiv and OpenAlex.
- Cross-encoder re-ranking and RRF fusion across providers (SearXNG already merges its engines).
- Redis cache of searches and pages.
- `staleness-audit`, `gap-map` and `study-plan`.
- Contradictions between two vault notes (M4).
- MCP, the demo vault and the README (GRA-006).

## Open questions for the spec gate

1. **Privacy of the web queries.**
   - The Planner builds its queries from vault text. Those queries go to DuckDuckGo, Brave, Bing and the other
     SearXNG engines, so vault topics leave the machine.
   - **(a) Recommended:**
     - queries built from the vault only when `VAULT_CLOUD_CONSENT=true`;
     - never from excluded folders or `private` notes (the `VaultAwareLLM` filter already drops them);
     - without consent, the queries come from the user's topic text only, and the Planner does not see the vault.
   - **(b)** Always allow the queries, because a query is short and is not a note.
2. **How each page is processed.**
   - **(a) Recommended:** one `extract` call per page with the untrusted header. The call returns the passages
     relevant to the query.
     - P0's injection flag then points to one page, so only that page is dropped.
     - Cost: one call per page.
   - **(b)** No call per page. The relevant passages are picked locally with e5. The page text reaches P0 only in
     the draft call. If that call is flagged, every web evidence of the run is dropped.
3. **Web budget per run.**
   - Recommended:
     - at most 4 queries and 5 results per query;
     - at most 8 pages fetched, with a 10 s timeout each;
     - at most 20,000 characters of text per page;
     - `robots.txt` respected;
     - a 1 s pause between SearXNG queries (risk R1).
4. **Contradictions.**
   - **(a) Recommended:** one `judge` call per claim that cites both vault and web evidence. It asks whether the web
     evidence contradicts the vault evidence. If it does, the claim goes to "Contradicts your notes" with both
     citations.
     - This catches contradictions only where the draft put both sources on the same point.
   - **(b)** For every web claim, retrieve the vault for the same point and judge the pair. This catches more, but
     costs one retrieval and one `judge` call per web claim.
5. **Planner alias.** PLAN §5.5 says `fast`; `smart` is better at turning gaps into queries.
   - Recommended: `fast`, configurable (`PLANNER_ALIAS`).

## Risks
- **SearXNG engines block or rate-limit (R1):** several engines, a pause between queries, vault-only fallback.
- **Prompt injection through web pages (R8):** untrusted header; flagged pages dropped; evidence never becomes
  instructions; the web agent can only search and fetch; P0's regex heuristic misses paraphrased attacks unless the
  optional Prompt Guard 2 classifier is set up.
- **Vault topics leaving the machine through queries:** question 1.
- **Free-tier quotas:** one `extract` call per page plus one `judge` call per claim. The budget in question 3
  limits a run to about 8 + 1 + 1 + (claims × 2) calls.
- **Pages that need JavaScript:** recorded as "not extractable"; Crawl4AI comes later.

## Spec gate decisions (2026-11-25)
1. Web queries use vault text only with `VAULT_CLOUD_CONSENT=true`, never from excluded folders or private notes;
   without consent they come from the topic text only.
2. One `extract` call per page, marked untrusted; a flagged page is dropped on its own.
3. Budget per search round: 4 queries, 5 results each, 8 pages, 10 s timeout, 20,000 characters, `robots.txt`
   respected, 1 s between SearXNG queries.
4. Contradictions: one `judge` call per claim that cites both vault and web evidence.
5. Planner alias `fast`, configurable with `PLANNER_ALIAS`.
