# Proposal — GRA-006 (MVP close): MCP servers, demo vault, `make demo` and the portfolio README

**Inputs:**
- PLAN §7.1 (MCP servers), §13 ("MVP", 2026-11-24: MCP at the end of the MVP; presentation with a portfolio README,
  a demo vault of ~30–50 notes, `make demo` and screenshots, no live demo) and the README skeleton in §12.
- GRA-001 – GRA-005 (archived): the ports `GraphQuery`, `VectorStore`, `CommunityStore` and `VaultReader`, the
  retrievers `vector`, `local` and `global`, the `ask` and `deep-research` modes, and the privacy policy
  (`VAULT_CLOUD_CONSENT`, excluded folders, the `private` tag).
- System requirements REQ-01 (read-only vault), REQ-13 and REQ-21 (consent and exclusions).

## Problem
The MVP works, but only from this repo's CLI, and only on the author's private vault. Three things are missing:
- other clients (Claude Code, Obsidian plugins) cannot use the vault graph;
- a reader of the repo cannot run anything without a vault of their own;
- the README is still the M0 skeleton.

## Scope

1. **`services/mcp`: read-only MCP servers** over the existing ports. The agents keep calling the ports directly.
   - `vault-mcp`: `search_notes(q, mode)` (vector, local or global), `get_note(path, heading)`, `backlinks(path)`,
     `unresolved_links(limit)`, `orphans(limit)`, `notes_by_tag(tag)`.
   - `graph-mcp`: `shortest_path(a, b)`, `community_of(note)`, `community_summaries(top_k)`.
   - The PLAN §7.1 tools that need later milestones stay out (see "Out of scope").
   - Python MCP SDK, stdio transport, one entry point per server (`python -m mcp_servers vault|graph`).
   - The same privacy policy as the agents, enforced inside the server (question 1).
   - Contract tests per tool: input schema, output shape, and nothing from excluded or `private` notes ever
     returned.
2. **Demo vault** in `demo/vault/` (~30–50 English notes on one study topic, written for this repo, public).
   - Real Obsidian features: wikilinks with headings and aliases, embeds, tags, frontmatter, a `private` note,
     an excluded folder.
   - Planted cases that the demo shows: a hidden link, an orphan, an unresolved link, and a note that a web page
     contradicts.
3. **`make demo`**: index the demo vault, then run one `ask` and one `deep-research` on it, stopping at approval.
   - It must never touch the author's vault or its index (question 2).
4. **Portfolio README** (English), following the PLAN skeleton for what the MVP has:
   - the problem, the concepts, an architecture diagram and the key ADRs;
   - the two modes, with a real note as the example;
   - the evaluation table;
   - "run it on your own vault";
   - limitations and what comes after the MVP.
5. **Screenshots** for the README: the terminal preview before approval, the written note in Obsidian, and the
   graph in Neo4j Browser (question 4).

## Out of scope
- `web-mcp`, `scholar-mcp` and `code-mcp`: their tools are later milestones (Crawl4AI, PyPI and GitHub, arXiv and
  OpenAlex, the sandbox).
- The graph tools `local_search` and `global_search` as separate tools (they are modes of `search_notes`),
  `prerequisites` (M4) and `text2cypher` (out of the MVP).
- An MCP tool that starts a research run or approves a note. Approval stays in the CLI, so it stays human.
- HTTP or SSE transport, the API and the UI (M7).
- A live demo or a replay site.

## Open questions for the spec gate

1. **What the MCP servers may return.** An MCP client such as Claude Code sends tool results to a cloud model, so
   the vault text in them leaves the machine.
   - **(a) Recommended:**
     - the servers apply the agents' policy;
     - with `VAULT_CLOUD_CONSENT=false` they return paths, headings and titles only, with no note text;
     - excluded folders and `private` notes are never returned in any form, not even as a path in `backlinks`
       or `orphans`.
   - **(b)** Always return text, because the user chose to connect the client.
2. **Where the demo runs.** There is one Neo4j Community database per container.
   - **(a) Recommended:** reuse the `neo4j-test` container (port 7688) for the demo, with its own `.env.demo`.
     - The author's index on 7687 is never touched.
     - `make demo` wipes and re-indexes 7688.
     - Cost: running the integration tests wipes the demo index.
   - **(b)** A third container `neo4j-demo` (port 7689). It keeps both, but needs about 1 GB more RAM, close to
     the 8 GB limit.
3. **The numbers in the README.** The real-vault eval runs of GRA-002 and GRA-003 (B0 vs B2 vs B3) are still open.
   - **(a) Recommended:** run them before the README, through P0's free tiers. This means the 10% human review of
     the 30 questions, then `make eval`.
   - **(b)** Publish the README with the table marked "pending" and fill it in later.
   - **(c)** Measure on the demo vault only. This is cheaper, but 30–50 notes say little about multi-hop questions.
4. **Screenshots.**
   - **(a) Recommended:**
     - the terminal ones are rendered from real runs into PNG by a script in the repo;
     - the user takes the Obsidian one (the written note and the graph view);
     - the Neo4j Browser one is taken in the built-in browser.
   - **(b)** The user takes all of them.
5. **The demo vault's topic.**
   - **(a) Recommended:** "Retrieval-augmented generation", the topic of the real run. A reader recognises it,
     and the web has pages that agree and disagree.
   - **(b)** A topic far from AI (e.g. coffee brewing), to show the system is not tied to one field.

## Risks
- **An MCP server returning private text.** Contract tests over the planted `private` note and the excluded
  folder, for every tool.
- **The demo touching the real vault or its index.** `make demo` reads only `demo/vault` and refuses to run when
  its Neo4j URI is 7687.
- **The README promising more than the MVP does.** Every claim in it points to a test, a run or a `review.md`.

## Spec gate decisions (2026-11-25)
1. The MCP servers apply the agents' privacy policy: with `VAULT_CLOUD_CONSENT=false` they return paths, headings and
   titles only, never note text. Excluded folders and `private` notes are never returned in any form.
2. The demo indexes into the `neo4j-test` container (port 7688) with its own `.env.demo`. `make demo` wipes and
   re-indexes 7688 and refuses to run against 7687.
3. The README's evaluation table uses real numbers. The user first does the 10% human review of the 30 questions,
   then `make eval` runs B0, B2 and B3 on the real vault through P0's free tiers.
4. Screenshots: a script in the repo renders the terminal ones from real runs. The Neo4j Browser one is taken in the
   built-in browser; the user takes the Obsidian ones. The demo vault's topic is retrieval-augmented generation.
