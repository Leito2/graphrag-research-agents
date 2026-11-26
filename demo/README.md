# Demo vault

`demo/vault/` is a small Obsidian vault written for this repository: 44 English notes about retrieval-augmented
generation (RAG). It is public, holds no personal data, and exists so anyone can run the system without a vault of
their own. `.env.demo` (added in a later task) points the system at it, with `VAULT_EXCLUDE=.obsidian,_private`.

The notes are grouped in theme folders (`01 Foundations`, `02 Indexing`, `03 Retrieval`, `04 GraphRAG`,
`05 Evaluation`, `06 Safety`, `07 Agents`, `08 Inbox`). They use YAML frontmatter with `tags` and `aliases`, inline
and nested tags (`#rag/retrieval`), wikilinks with headings and aliases, an embed and a fenced code block that
contains a fake link the parser must ignore.

The output folder `99 - Research Agent/` does not exist yet. Approved research notes are written there, and it is
listed in `.gitignore`.

## Planted cases

Each case is there on purpose, so a run can show what the system finds.

| Case | Where | What to expect |
|---|---|---|
| Excluded folder | `demo/vault/_private/` (`Journal 2026.md`, `Salary Notes.md`) | Never indexed, never sent to a model. |
| Link into the excluded folder | `01 Foundations/RAG Study Plan.md` links to `[[Journal 2026]]` | Not a gap: the resolver knows the note is excluded. |
| Private note | `08 Inbox/Job Interview Prep.md` (frontmatter tag `private`) | Not indexed, although it is outside `_private/`. |
| Orphan | `08 Inbox/Cache Warmup Idea.md` | No links in and none out, so `orphans` lists it. |
| Unresolved link | `02 Indexing/Chunking.md` links to `[[Late Chunking]]`, which does not exist | One gap in the `report`. |
| Hidden link | `03 Retrieval/Reciprocal Rank Fusion.md` and `03 Retrieval/Hybrid Search.md` | Clearly related, but no link between them in either direction. A good link suggestion. |
| Contradicted claim | `03 Retrieval/BM25.md` says "BM25 needs a GPU to be fast" | False: BM25 runs on CPU with an inverted index. The fact auditor should find web sources that contradict it. |

Every other wikilink resolves. `tests/test_req_74_demo_vault.py` checks all of this with the real parser and
resolver, so the cases cannot drift without a test failing.
