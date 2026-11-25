# Requirements (EARS) — GRA-004 (M5, MVP part): the `ask` research agent with human approval

Ids continue the system numbering. These system requirements also apply to the `ask` mode:
- REQ-05 (insufficient evidence);
- REQ-07 (the gateway has no provider);
- REQ-08 (every claim cited);
- REQ-11 (approval before writing);
- REQ-12 (new files only, inside the output folder);
- REQ-13 and REQ-21 (consent, exclusions, redaction);
- REQ-14 (deterministic routing).

REQ-01, REQ-03 and REQ-04 name the Planner and contradictions. In `ask` there is no Planner and no contradiction
check in the MVP, so REQ-48, REQ-50 and REQ-51 state what they mean for this mode. Each requirement maps to a test
`test_req_<id>_*` traced in `review.md`.

## Investigation

### REQ-48 Event-driven
WHEN a user submits a question in the `ask` mode THEN the System SHALL create a durable thread with a `thread_id`,
retrieve vault evidence with the configured retrieval mode (`local` by default), and draft a cited answer with the
shared Answerer.

### REQ-49 Event-driven
WHEN a draft answer is ready THEN the Fact-Auditor SHALL record a high-severity finding for every claim:
- whose cited evidence no longer matches the index by content hash (stale), or
- that the `judge` alias does not find supported by its cited evidence (unsupported), or
- that no judge could check: invalid output, or a verdict from a degraded fallback (unverified). The note
  names this case `unverified`, never `unsupported`, and lists `fact_auditor` as a degraded step (REQ-52).
  Amended at verify on 2026-11-25, finding F7.

### REQ-50 Event-driven
WHEN the Fact-Auditor reports high-severity findings and the iteration counter is below the configured maximum
(2 by default) THEN the System SHALL:
- retrieve again with one query per flagged claim, and
- draft and audit the answer again.

### REQ-51 Unwanted behavior
IF the maximum number of iterations is reached with open high-severity findings THEN the System SHALL:
- remove the flagged claims from the answer;
- list them in the note with their reason;
- mark the note's confidence as `degraded`.

IF no claim remains THEN the note SHALL say "insufficient evidence" (REQ-05).

### REQ-52 Unwanted behavior
IF any LLM call of the investigation was answered by a degraded gateway provider THEN the System SHALL mark the
note's confidence as `degraded` and SHALL name the affected steps in the preview.

## Approval and durability

### REQ-53 Event-driven
WHEN an investigation pauses for approval THEN the CLI SHALL show the full note and the path it would be written to,
and SHALL wait for approve or reject. A rejected note SHALL NOT be written, and its thread SHALL end.

### REQ-54 Event-driven
WHEN `resume <thread_id>` is run for an investigation that is waiting for approval or was interrupted THEN the
System SHALL continue it from its last checkpoint without repeating completed steps.

## Writing

### REQ-55 Ubiquitous
THE Writer SHALL save an approved note as a new file named `YYYY-MM-DD <slug>.md` in the research output folder,
created exclusively, with a numeric suffix when the name exists. The note SHALL have:
- frontmatter with the question, mode, date, `thread_id`, confidence, models and the tag `research-agent`;
- every claim followed by its citations as `[[note#Heading]]`;
- the suggested edits as a list that is never applied.

## Live communities

### REQ-56 Event-driven
WHEN `ingest communities` is run THEN the System SHALL compute and summarize the live index's communities with the
rules of REQ-42 and REQ-43, so that the `global` retrieval mode works outside evaluation.
