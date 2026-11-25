# Proposal — GRA-004 (M5, MVP part): research agents, `ask` and `deep-research`, with human approval

**Inputs:**
- PLAN §2.2, §5, §6, §7.2, §8 and §13 ("MVP", 2026-11-24).
- The GRA-001 index, the GRA-002 Answerer and evaluation, and the GRA-003 local and global retrievers.
- System requirements REQ-01, REQ-03 – REQ-09, REQ-11 – REQ-14 and REQ-21 in
  `../graphrag-research-system/requirements.md`.

## Problem
P4 can index the vault and answer one question from it, but only inside the evaluation harness. Nothing yet turns
a question into a checked, cited note in the vault. The MVP needs two user-facing modes:
- `ask`: answer one concrete question from the vault, check every citation, and save the answer as a note after
  the user approves it.
- `deep-research`: research a topic on the web while taking into account what the vault already says. The note
  separates "You already know", "New" and "Contradicts your notes".

## Scope

1. **Runtime graph (LangGraph, `services/agents`).**
   - The deterministic Leader (`research/leader.py`) routes every step (REQ-14).
   - A Postgres checkpointer keeps each investigation under a `thread_id`, so one that waits for approval or
     crashes can be resumed (REQ-01).
   - Unit tests use the in-memory checkpointer.
2. **`ask` mode:** vault_analyst → fact_auditor ⟲ → synthesis → interrupt → writer. There is no Planner and no
   Critic.
   - **Vault Analyst:** retrieves through a configured mode, `local` (B2) by default, and returns `Evidence`.
   - **Fact-Auditor**, no contradictions in the MVP. Its checks:
     - each cited chunk's `content_hash` still matches the index (no stale quote);
     - the `judge` alias confirms that the evidence supports the claim.
     - Unsupported or stale claims are high-severity findings: the analyst re-retrieves with targeted queries
       until `max_iterations` (REQ-03, REQ-04).
   - **Synthesis:** reuses the shared Answerer: cited claims, or "insufficient evidence" (REQ-05, REQ-08).
   - **Writer:** no LLM. Writes a new Markdown note in `RESEARCH_OUTPUT_DIR` only, never overwriting
     (REQ-12).
3. **`deep-research` mode, web only:**
   - **Vault Analyst:** summarizes what the vault knows about the topic and lists the gaps.
   - **Planner:** turns the gaps into web queries (structured output, `fast` alias).
   - **Web Researcher:**
     - SearXNG search, deduplicated by canonical URL;
     - page extraction (see open question 3);
     - one extraction call per page with the page marked untrusted (ADR-6, REQ-09).
   - **Fact-Auditor:** the same checks as in `ask`, run on vault and web evidence.
   - **Synthesis:** a note in three sections, "You already know" (vault), "New" (web) and "Contradicts your notes"
     (web against vault, judged by the `judge` alias only when both are cited for the same point).
   - If every search provider fails, the run continues in vault-only mode and records the degraded providers
     (REQ-06).
4. **Human approval from the CLI:**
   - `python -m agents ask "…"` and `python -m agents research "…"` run until the interrupt.
   - The command prints a preview and asks approve / reject.
   - `python -m agents resume <thread_id>` resumes a pending investigation later.
5. **Gateway failure (REQ-07):** when no provider is available, the investigation stops with a status that names
   the gateway, and nothing is written.
6. **`python -m ingest communities`:** computes and summarizes the live index's communities, so the global mode
   works outside evaluation (deferred from GRA-003).
7. **Evaluation of the agents:**
   - A small fixture set run end to end on the synthetic vault, with ScriptedLLM and a fake web.
   - Planted cases: a stale citation, an unsupported claim, and a web page with an injection attempt.

## Out of scope
- The `staleness-audit`, `gap-map` and `study-plan` modes.
- The Scholar, Vision Auditor and Code Verifier agents.
- The Critic (`judgekit`).
- Contradictions between notes (M4).
- PyPI, GitHub, arXiv and OpenAlex.
- Cross-encoder re-ranking of web results.
- Redis web cache.
- API, SSE and UI.
- Recording `Finding` nodes in the graph. The note is the long-term memory in the MVP.

## Open questions for the spec gate

1. **Split this milestone.**
   - **(a) Recommended.** GRA-004 = runtime graph + `ask` + approval + Writer + `ingest communities`, and
     GRA-005 = `deep-research` with web. MCP, demo vault and README move to GRA-006.
     - Each gate stays small.
     - `ask` is usable, end to end, before any web code exists.
   - **(b)** One milestone for both modes, as written above.
2. **The ask mode's default retrieval.**
   - **(a) Recommended:** `local` (B2) until real numbers exist, configurable per run.
   - **(b)** `vector` (B0).
3. **Page extraction for the web.**
   - **(a) Recommended:** `httpx` + `trafilatura` in the MVP. No browser, low RAM. Pages that need JavaScript
     are recorded as "not extractable".
   - **(b)** Crawl4AI in Docker, with Chromium (about 1 GB of RAM, risk R2 on 8 GB), as PLAN §6 wrote it.
   - (a) keeps a port, so Crawl4AI can be added later without touching the agents.
4. **Prompt-injection handling (ADR-6).**
   - P0 already scans requests marked with `X-Untrusted-Content: true` and reports `X-Guardrail-Flags`. Its
     default mode is `monitor`.
   - Recommended: P4 sends every web page with that header and drops any page whose call comes back flagged
     `injection`, recording it.
   - P0's Prompt Guard 2 classifier is optional: it needs you to accept Meta's licence on Hugging Face and
     download the model. Without it, only P0's regex heuristic runs (100% recall on direct attacks, 0% on
     paraphrased ones, per P0's bench).
   - Do you want to set up the classifier? (Not a blocker.)
5. **Note format.**
   - Recommended:
     - file `YYYY-MM-DD <slug>.md`, with a numeric suffix if the name exists (never overwrite);
     - frontmatter: question, mode, date, thread_id, confidence, models, `tags: [research-agent]`;
     - every claim with `[[note#Heading]]` or URL citations;
     - "Suggested edits" as a list that is never applied.
6. **Fact-Auditor loop in `ask`.**
   - Recommended: up to 2 re-retrievals (`max_iterations = 2`). Each costs one retrieval and one `judge` call
     per claim.
   - When the limit is reached, unsupported claims are removed and the note is marked `degraded`.

## Spec gate (approved 2026-11-25)
1. **Split.** GRA-004 covers the runtime graph, `ask`, CLI approval, the Writer and `ingest communities` (scope
   items 1, 2, 4, 5 and 6, and item 7 without the web cases). `deep-research` with web moves to GRA-005. MCP, the
   demo vault and the README move to GRA-006.
2. `ask` retrieves with `local` (B2) by default, configurable per run.
3. Web pages are extracted with `httpx` + `trafilatura` behind a port; Crawl4AI later. *(GRA-005.)*
4. Web pages are sent with `X-Untrusted-Content: true`, and pages flagged `injection` are dropped and recorded.
   The Prompt Guard 2 classifier stays optional. *(GRA-005.)*
5. Note format as recommended above.
6. Fact-Auditor: up to 2 re-retrievals; then unsupported claims are removed and the note is `degraded`.

## Risks
- **LangGraph and checkpointer APIs move fast.** Pin versions; check the Postgres saver and `interrupt` API at
  apply time.
- **SearXNG engines block or rate-limit (R1).** Several engines, a per-provider timeout, vault-only fallback.
- **Prompt injection through web pages (R8).** Untrusted header, dropped flagged pages, evidence never becomes
  instructions, the web agent has no tools besides search and fetch.
- **Writing over the user's notes (R4).** Path validation against traversal and symlinks, exclusive file
  creation, a CI test that the vault outside the output folder is never touched.
- **Free-tier quotas.**
  - Auditing costs one `judge` call per claim.
  - The `judge` alias is local (Gemma 3 4B), so it is free but slower.
