---
tags: [rag, safety, rag/safety]
---
# Access Control

A RAG system must respect who may read what. A note marked private or placed in an excluded folder must never be indexed, retrieved or sent to an outside model.

Layers of defence:
- exclude folders and tags at indexing time, so the data is never stored;
- apply [[Metadata Filtering]] at query time for per-user rules;
- block generated queries that could read hidden data ([[Text2Cypher]]);
- send text to a cloud model only with explicit consent.

A common mistake is to filter only in the prompt ("do not mention private notes"). The model has already seen the text by then, so [[Prompt Injection]] could still reveal it.

Also keep the vault read-only for the system. Write access, if any, goes to one dedicated folder after human approval.

#rag/safety
