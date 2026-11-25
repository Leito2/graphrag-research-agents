# Requirements (EARS) — GRA-002 (M2): evaluation harness and baseline B0

Ids continue the system numbering in `../graphrag-research-system/requirements.md`. These system requirements also
apply here: REQ-05 (insufficient evidence), REQ-07 (gateway down), REQ-08 (claims cite evidence), REQ-13 (no
vault content to the cloud without consent) and REQ-21 (exclusions and redaction; see open question 1 in
`proposal.md`). Each requirement maps to a test `test_req_<id>_*` and is traced in `review.md`.

## LLM access

### REQ-22 Ubiquitous
THE System SHALL send every language-model request through the LLM gateway under a named alias, and SHALL record
for each request the alias, the model and provider that answered, and the token counts, without any vault text.

### REQ-23 Unwanted behavior
IF a request would carry vault text while `VAULT_CLOUD_CONSENT` is false THEN the System SHALL use only an alias
whose providers all run locally, and SHALL refuse the request when no such alias is configured.

### REQ-24 Ubiquitous
THE System SHALL NOT include text from excluded folders or from notes tagged private in any language-model
request.

## Evaluation snapshot

### REQ-25 Event-driven
WHEN an evaluation snapshot is created THEN the System SHALL copy every eligible note to a folder outside both the
repository and the vault, and SHALL write a manifest with each note's path and content hash.

### REQ-26 Event-driven
WHEN an evaluation run starts THEN the System SHALL verify the snapshot against its manifest and SHALL refuse to run
if any note is missing, extra or changed.

### REQ-27 Ubiquitous
THE System SHALL NOT write note text, generated questions, expected answers or model answers inside the
repository; only manifests, configuration and aggregate metrics.

## Question sets

### REQ-28 Event-driven
WHEN a question set is generated THEN every question SHALL record its type (one-hop, multi-hop, comparison,
global or unanswerable), its source notes and its expected answer, and the share of each type SHALL be within
5 points of 30 / 30 / 15 / 10 / 15 percent.

### REQ-29 Ubiquitous
THE System SHALL generate questions with a model alias whose first provider is of a different model family than
the first provider of the answering alias.

### REQ-30 Event-driven
WHEN a question set is generated THEN the System SHALL draw a stratified review sample of 10% of the questions (at
least one per type), and SHALL NOT report metrics on that set until a review is recorded for every sampled question.

### REQ-31 Event-driven
WHEN a review is recorded THEN the System SHALL report the share of rejected questions per type and SHALL exclude
rejected questions from every metric.

### REQ-32 Event-driven
WHEN the hidden-link set is built THEN the System SHALL remove a seeded random 10% of the resolved note-to-note
wikilinks from a copy of the snapshot, index that copy, and keep the removed links as the ground truth.

## Baseline B0 and retrieval modes

### REQ-33 Event-driven
WHEN a question is answered in the `vector` retrieval mode THEN the System SHALL use only the top-k chunks by vector
similarity as evidence, and SHALL cite the chunks each claim uses or answer "insufficient evidence".

### REQ-34 Ubiquitous
THE System SHALL answer in every retrieval mode with the same index, chunks, embeddings, prompt and answering alias,
so that modes differ only in how evidence is retrieved.

## Evaluation run

### REQ-35 Event-driven
WHEN an evaluation run completes THEN the System SHALL report, per question type and retrieval mode: answer
correctness, citation precision, abstention F1 on unanswerable questions, and Recall@10 on hidden links, together
with the snapshot id, the set version and the aliases used.

### REQ-36 Unwanted behavior
IF any judgment in a run was produced by a degraded provider (the gateway's mock or a model marked degraded) THEN the
System SHALL mark the run invalid and SHALL NOT report its scores as results.

### REQ-37 Event-driven
WHEN a review sample has been both judged by the model and reviewed by hand THEN the System SHALL report the
agreement between the judge and the human review.

### REQ-38 Ubiquitous
THE System SHALL be able to run the whole evaluation pipeline on a fixture vault against the gateway's mock
provider, with no network access, so that CI checks it on every change.
