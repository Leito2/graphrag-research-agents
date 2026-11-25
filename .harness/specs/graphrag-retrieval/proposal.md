# Proposal — GRA-003 (M3): GraphRAG retrieval, local (B2) and global (B3), and the graph tools

**Inputs:** PLAN §4.3 and §13 ("MVP", decisions Q16 and Q17 of 2026-11-24), GRA-001 (structural graph) and GRA-002
(evaluation harness, B0). System requirements in `../graphrag-research-system/requirements.md`, GRA-002 requirements in
`../baseline-eval/requirements.md`.

## Problem
B0 answers from the k chunks most similar to the question. It cannot follow the links the user wrote:
- a question whose answer spans two linked notes only finds the note that sounds like the question;
- a question about the vault as a whole ("what are my main themes?") has no single chunk to find.

GraphRAG adds both, and the GRA-002 harness can now measure what each one adds over B0.

## Scope
1. **Local mode (B2, decision Q16):**
   - Start from B0's vector hits.
   - Add the chunks of the notes linked from or to those notes: one hop, `LINKS_TO` and backlinks, with a cap of
     neighbors per note.
   - Re-rank everything against the question and keep the best k.
   - Course-folder links, unresolved links and excluded notes never expand.
   - Expanding through shared tags is a configurable variant, measured separately.
2. **Global mode (B3, decision Q17):**
   - Leiden communities over notes and their note-to-note links, without folders or unresolved targets.
   - One summary per community, reused while its members and their content are unchanged, and refreshed in batch
     rather than live.
   - Questions are answered by map-reduce over the summaries, citing communities and their notes.
3. **Graph tools with fixed, parameterized Cypher** (ADR-002 first half): backlinks of a note, shortest path
   between two notes, orphan notes, unresolved links, most central notes (PageRank). They are read-only and
   bounded. Text2Cypher stays out of the MVP (decision Q15).
4. **Evaluation:** `local` and `global` become modes of the GRA-002 run, on the same snapshot, set and answering
   alias. The report adds each mode's difference to B0 in percentage points, per question type.

## Out of scope
Concept extraction, Graphiti and hybrid search with BM25 (M4); Text2Cypher; the agents that will call these
tools (GRA-004); MCP exposure of the tools (end of the MVP); Microsoft GraphRAG and LightRAG baselines (M8).

## Open questions for the spec gate
1. **Re-ranking in local mode.**
   - (a) The cosine between the question and each candidate chunk, with the e5 vectors already stored. No new
     model and no new cost.
   - (b) A cross-encoder re-ranker (for example bge-reranker-base, about 1 GB). Usually more precise, but it means
     another model, another download and more CPU time per question.
2. **Alias for community summaries.**
   - `extract` (Gemma 4 26B, batch priority, exact cache in P0) fits a one-off batch job.
   - `smart` is the answering alias: the same quality, but it competes for the same quota.
3. **Community levels.** Leiden can return a hierarchy. Using only the final level keeps one summary per
   community, so there is less to generate and review. Several levels would help very broad questions.

## Spec gate (approved 2026-11-25)
1. Local re-ranking uses the cosine between the question and the e5 vectors already stored. A cross-encoder is a
   later, measured variant.
2. Community summaries use the `extract` alias.
3. Only the final Leiden level is used in the MVP.

## Risks
- **Summary cost:** dozens of communities × one summary each. Batch generation, reuse by content hash, and
  free-tier quotas.
- **Hub notes** (index notes, course overviews) could dominate local expansion. Mitigated by the neighbor cap and
  the re-rank.
- **GDS** must be present in every Neo4j used for evaluation, not only the main one.
