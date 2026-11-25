# Requirements (EARS) — GRA-003 (M3): GraphRAG retrieval and graph tools

Ids continue the system numbering. These requirements also apply: REQ-05, REQ-08, REQ-10 (Text2Cypher stays out, but
the tools must not write), REQ-13, REQ-21, REQ-23, REQ-24, REQ-34 (modes differ only in retrieval) and REQ-35 –
REQ-36 (evaluation report and validity). Each requirement maps to a test `test_req_<id>_*` traced in `review.md`.

## Local mode (B2)

### REQ-39 Event-driven
WHEN a question is answered in the `local` mode THEN the System SHALL take the top-k chunks by vector similarity,
add the chunks of the notes those chunks' notes link to and are linked from (one hop), and use as evidence the
best chunks of the seeds and the best chunks of the neighbors, each ranked against the question, with a configured
share of the k slots reserved for neighbor chunks.

*Amended 2026-11-25 during apply, approved by the supervisor.* The original wording ("rank all candidates and use
the best k") returns exactly B0's chunks when the ranking is the same vector similarity, because the k most similar
chunks are always among the candidates. Without a reserved share, B2 would equal B0 by construction.

### REQ-40 Ubiquitous
THE System SHALL expand the local mode only through links between two indexed notes, never through links to
folders, to unresolved targets or to excluded notes, and SHALL add at most a configured number of neighbor notes per
seed note.

### REQ-41 Optional feature
WHERE the local mode is configured to expand through shared tags THEN the System SHALL also add, within the same
per-note cap, notes that share a tag with a seed note, and SHALL report the run as a separate mode variant.

## Global mode (B3)

### REQ-42 Event-driven
WHEN communities are computed THEN the System SHALL group the indexed notes into communities using only
note-to-note links, and SHALL store each note's community.

### REQ-43 Event-driven
WHEN community summaries are refreshed THEN the System SHALL generate a summary only for communities whose member
notes or note contents changed since their stored summary, and SHALL reuse every other stored summary.

### REQ-44 Event-driven
WHEN a question is answered in the `global` mode THEN the System SHALL ask the question of each community summary,
keep only the partial answers that address it, and answer from those, with every claim citing the communities it
comes from.

### REQ-45 Unwanted behavior
IF communities or their summaries are missing or older than the index THEN the `global` mode SHALL refuse to answer
with an error that says how to refresh them, and the other modes SHALL keep working.

## Graph tools

### REQ-46 Ubiquitous
THE System SHALL offer fixed, parameterized, read-only graph tools: backlinks of a note, shortest path between two
notes, orphan notes, unresolved links with their incoming counts, and the most central notes. Each tool SHALL take
only typed parameters and SHALL return at most a configured number of rows.

## Evaluation

### REQ-47 Event-driven
WHEN an evaluation run completes in the `local` or `global` mode THEN the System SHALL report, per question type, the
difference to the B0 run on the same snapshot, set and answering alias, in percentage points.
