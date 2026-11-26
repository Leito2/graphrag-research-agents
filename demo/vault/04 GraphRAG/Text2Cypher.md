---
tags: [rag, graph, rag/graph]
---
# Text2Cypher

Text2Cypher turns a natural-language question into a Cypher query for a graph database, so the answer comes from exact data instead of similarity.

Example question: "Which notes link to Chunking?" Expected query shape: match notes that have a link relation to the Chunking note, return their titles, with a LIMIT.

Safety rules are essential:
- run the query on a read-only connection;
- reject any query with write clauses such as CREATE, DELETE or MERGE;
- require a LIMIT;
- never show the raw database error to the model.

The generated query comes from model output, so treat it like untrusted input, as in [[Prompt Injection]]. The query should also respect [[Access Control]] rules for hidden notes.

It works on a [[Knowledge Graphs|knowledge graph]].

#rag/graph
