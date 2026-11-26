# Requirements (EARS) — GRA-005 (M5 + M6, MVP part): `deep-research` with the web

Ids continue the system numbering. These requirements also apply to the `deep-research` mode:
- system: REQ-05 (insufficient evidence), REQ-07 (the gateway has no provider), REQ-08 (every claim cited),
  REQ-09 (web content is untrusted), REQ-11 (approval before writing), REQ-12 (new files only, inside the output
  folder), REQ-13 and REQ-21 (consent, exclusions, redaction), REQ-14 (deterministic routing);
- GRA-004: REQ-49 (the Fact-Auditor's findings, `unverified` included), REQ-51 (claims removed at the iteration
  limit), REQ-52 (degraded steps), REQ-53 (approval), REQ-54 (resume) and REQ-55 (file name and frontmatter).

REQ-06 (vault-only fallback) and REQ-50 (targeted re-retrieval) are stated for this mode by REQ-62 and REQ-65.
Each requirement maps to a test `test_req_<id>_*` traced in `review.md`.

## Planning

### REQ-57 Event-driven
WHEN a user submits a topic in the `deep-research` mode THEN the System SHALL:
- create a durable thread with a `thread_id`;
- retrieve vault evidence with the configured retrieval mode (`local` by default);
- ask the Planner (alias `PLANNER_ALIAS`, `fast` by default) for the points the vault already covers and at most 4
  web queries for the gaps.

### REQ-58 Unwanted behavior
IF `VAULT_CLOUD_CONSENT` is false THEN the Planner SHALL build the web queries from the topic text only, and SHALL
NOT receive vault content. Web queries SHALL never contain text from excluded folders or private notes (REQ-21).

## Web research

### REQ-59 Ubiquitous
THE Web Researcher SHALL keep every search round within these limits:
- at most 4 queries, with at least 1 s between two SearXNG queries;
- at most 5 results per query, deduplicated by canonical URL;
- at most 8 pages fetched, each with a 10 s timeout and at most 20,000 characters of text;
- no page whose `robots.txt` disallows it.

### REQ-60 Event-driven
WHEN a page has been fetched and its text extracted THEN the System SHALL make one `extract` call for that page,
marked as untrusted content, that returns the passages relevant to the query. Each page kept SHALL become one web
`Evidence` that is `untrusted`, with the URL as its locator and the SHA-256 of the passages as its content hash.

### REQ-61 Unwanted behavior
IF the gateway flags a page's call as a prompt injection THEN the System SHALL drop that page's evidence and SHALL
list its URL in the note as dropped, with the reason. A page that could not be fetched or extracted SHALL be listed
in the same way, as "not extractable".

### REQ-62 Unwanted behavior
IF SearXNG fails, is blocked, is rate-limited or returns no usable page THEN the System SHALL continue with the
vault evidence only, SHALL mark the note's confidence as `degraded`, and SHALL name the failed provider in the note.

## Audit

### REQ-63 Event-driven
WHEN a draft is ready THEN the Fact-Auditor SHALL check:
- vault evidence as in REQ-49 (stale by content hash, then support by the `judge` alias);
- web evidence by support only, since it has no index to compare against.

### REQ-64 Event-driven
WHEN a claim cites both vault and web evidence THEN the Fact-Auditor SHALL make one `judge` call that decides
whether the web evidence contradicts the vault evidence.
- If it does, the claim SHALL go to "Contradicts your notes" with both citations.
- If the judge gives no usable verdict, the claim SHALL stay in its section and `fact_auditor` SHALL be listed as a
  degraded step.

### REQ-65 Event-driven
WHEN the Fact-Auditor reports high-severity findings and the iteration counter is below the configured maximum
(2 by default) THEN the System SHALL run one targeted query per flagged claim, on the vault for a claim that cites
only the vault and on the web for a claim that cites the web, and SHALL draft and audit again.

## Note and CLI

### REQ-66 Ubiquitous
THE `deep-research` note SHALL follow REQ-55 and SHALL group its claims in three sections:
- "You already know": claims that cite only vault evidence, or vault and web evidence that agree;
- "New": claims that cite only web evidence;
- "Contradicts your notes": claims found contradictory by REQ-64.

Web citations SHALL be written as `[title](url)`. The frontmatter SHALL list the search providers used and the
degraded ones. The note SHALL list the dropped pages (REQ-61).

### REQ-67 Event-driven
WHEN `python -m agents research "topic"` is run THEN the CLI SHALL behave as `ask` does for the preview, approval,
`--no-prompt`, `resume`, `pending` and exit codes (REQ-53, REQ-54, REQ-07).
