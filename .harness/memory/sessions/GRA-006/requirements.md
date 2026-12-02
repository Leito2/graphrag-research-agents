# Requirements (EARS) — GRA-006 (MVP close): MCP servers, demo vault, `make demo` and the portfolio README

Ids continue the system numbering. These system requirements also apply here:
- REQ-01 (the vault is read-only);
- REQ-13 (consent before vault text leaves the machine);
- REQ-16 (excluded folders and `private` notes are not indexed);
- REQ-21 (they never leave the machine).

Each requirement maps to a test `test_req_<id>_*` traced in `review.md`.

## MCP servers

### REQ-68 Ubiquitous
THE System SHALL provide two MCP servers over stdio, started with `python -m mcp_servers vault|graph`:
- `vault-mcp` with the tools `search_notes(q, mode)`, `get_note(path, heading)`, `backlinks(path)`,
  `unresolved_links(limit)`, `orphans(limit)` and `notes_by_tag(tag)`;
- `graph-mcp` with the tools `shortest_path(a, b)`, `community_of(note)` and `community_summaries(top_k)`.

Every tool SHALL declare a JSON input schema, and SHALL only read: no tool writes to the vault, the index or the
output folder.

### REQ-69 Event-driven
WHEN `search_notes(q, mode)` is called THEN `vault-mcp` SHALL:
- retrieve with that mode (`vector`, `local` or `global`; `local` by default);
- return at most 8 hits, each with its note path, heading and score, and with its text as REQ-71 allows.

### REQ-70 Unwanted behavior
IF a tool gets invalid input THEN the server SHALL answer with an MCP tool error that says which argument is wrong,
SHALL include no stack trace, and SHALL keep serving. Invalid input includes:
- an unknown mode;
- a note that is not in the index;
- a limit or `top_k` outside 1 – 50.

### REQ-71 Unwanted behavior
IF `VAULT_CLOUD_CONSENT` is false THEN no tool result SHALL contain note text. Results SHALL carry paths, headings,
titles, tags and scores only. Community summaries count as note text, since a model wrote them from notes.

### REQ-72 Ubiquitous
THE MCP servers SHALL never return anything from an excluded folder or a `private` note, in any form, the path
included.
- `get_note` on such a note SHALL give the same error as on a note that does not exist.

### REQ-73 Unwanted behavior
IF Neo4j or the embedder is unavailable THEN the tool SHALL answer with an MCP tool error that names the service,
and the server SHALL keep serving.

## Demo vault and `make demo`

### REQ-74 Ubiquitous
THE demo vault in `demo/vault/` SHALL hold between 30 and 50 English notes on retrieval-augmented generation. It
SHALL contain:
- one `private` note and one excluded folder;
- one orphan note;
- one unresolved link;
- one pair of related notes with no link between them (a hidden link);
- one note whose claim a well-known web page contradicts.

Every other wikilink SHALL resolve.

### REQ-75 Event-driven
WHEN `make demo` is run THEN the System SHALL:
- wipe and index `demo/vault` into the Neo4j at `bolt://localhost:7688`, using `.env.demo`;
- run one `ask` and one `deep-research` on it with `--no-prompt`;
- print both thread ids and the `resume` command that decides them.

Approved notes SHALL be written inside `demo/vault/` only.

### REQ-76 Unwanted behavior
IF the demo settings point at the main index (`NEO4J_URI` port 7687, or the value in `.env`), or `VAULT_PATH` is not
`demo/vault`, THEN `make demo` SHALL stop with exit code 2 before indexing or writing anything.

## README

### REQ-77 Ubiquitous
THE README SHALL:
- have every relative link and image path resolve to a file in the repo;
- show an evaluation table whose numbers equal those in `docs/results/eval-summary.json`.

That file is written from the real `make eval` runs. It holds aggregate scores only, never question or note text.
