# Proposal — GRA-002 (M2): evaluation harness with known ground truth, and the vector baseline B0

**Inputs:** PLAN §9 and §13 ("MVP", decided 2026-11-24), the GRA-001 review, `../graphrag-research-system/requirements.md`
(system requirements REQ-01 – REQ-21).

## Problem
The project's claim is that the vault's own links make retrieval better: "the graph added X pp on 2–3-hop
questions". That claim needs a fixed test bed before any GraphRAG code exists:
- a frozen copy of the vault;
- question sets whose answers are known;
- a baseline that differs from GraphRAG **only** in retrieval.

Without these, the comparison against B2/B3 in GRA-003 would mix several causes.

## Scope
1. **LLM access through P0.** One client for the `llm-gateway`, using aliases only (`smart` answers, `judge` grades,
   and a different family generates questions). The cloud-consent and exclusion rules apply to every call that
   carries vault text (REQ-13, REQ-21).
2. **Evaluation snapshot.** A frozen copy of the eligible notes, kept outside the repository and the vault, with a
   manifest of paths and content hashes. The manifest is the only part committed.
3. **Question sets v0:**
   - About 300 questions with known sources. The mix is 30% one-hop, 30% two-to-three-hop, 15% comparison,
     10% global and 15% unanswerable. A model of a different family from the answerer generates them.
   - A stratified 10% sample is reviewed by hand before any number is published.
   - A hidden-links set: 10% of the resolved note-to-note links are removed from the snapshot copy.
4. **Baseline B0:** the `vector` retrieval mode. It answers from the top-k chunks of the GRA-001 index (same chunks,
   embeddings, prompt and answering alias as every later mode), cites what it used, or says "insufficient evidence".
5. **Evaluation run and metrics, per question type:**
   - answer correctness (judge);
   - citation precision;
   - abstention F1 on unanswerable questions;
   - Recall@10 on hidden links.

   Results are written to MLflow, sanitized, with no vault text. CI runs the whole pipeline on a fixture vault
   against the gateway's `mock` provider.

## Out of scope (later milestones)
GraphRAG retrieval B2/B3 and the Cypher tools (GRA-003, M3); the agents, `ask` and `deep-research` modes, the
human approval and the Writer (GRA-004); the global questions' reference summaries beyond the set itself; Langfuse;
Microsoft GraphRAG and LightRAG (M8); Presidio (after the MVP, decision Q26 — see the open question below).

## Open questions for the spec gate
1. **REQ-21 and redaction.** REQ-21 says "SHALL redact personal data from every vault excerpt it sends". The
   decision of 2026-11-24 (Q26) moves Presidio after the MVP. There are two ways out:
   - (a) amend REQ-21 for the MVP to "exclusions + private tag + consent". Redaction then becomes a later
     requirement.
   - (b) keep REQ-21 and meet it with a lighter local redactor (emails, phone numbers, URLs with tokens, keys).

   GRA-002 is the first milestone that sends vault text to an LLM, so this has to be settled here.
2. **Local-only path when consent is false (REQ-13).** Every P0 alias that P4 may use starts with a cloud provider,
   except `judge` (Ollama). With consent off, P4 needs a local-only answering alias in P0 (a change in the
   `llm-gateway` repository) or must refuse to run. The spec states the behavior; the design picks the mechanism.
3. **Generator family.** The answering alias `smart` starts with Gemma 4. The only allowed alias that starts with a
   different family is `fast` (gpt-oss-20b on Groq), which is a smaller model. Accepting `fast` as the generator
   keeps decision Q14 ("a different model generates"). It may produce easier questions; the 10% review measures that.

## Spec gate (approved 2026-11-25)
1. REQ-21 stays as written. The MVP meets it with a light local redactor: emails, phone numbers, URLs that carry
   tokens, and API-key-like strings. Presidio comes after the MVP as an improvement.
2. A local-only alias `smart_local` (Ollama, then mock) is added to P0 and allowed for `agents-p4`. With consent
   off, every call that carries vault text uses it.
3. Questions are generated with `fast` (gpt-oss-20b, a different family from Gemma 4 in `smart`).

## Risks
- Question quality: generated questions can be ambiguous or leak their answer. Mitigated by the stratified review
  and the published rejection rate.
- Free-tier quota for ~300 generations + ~300 answers + judging per run: batch with priority `batch`, and cache
  in P0 (exact cache for the judge).
- Judge reliability: the local `judge` alias (Gemma 3 4B) is small. GRA-002 reports judge agreement on the
  hand-reviewed sample, so the reader can see how far to trust it.
