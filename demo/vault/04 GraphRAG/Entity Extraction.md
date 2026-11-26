---
tags: [rag, graph, rag/graph]
---
# Entity Extraction

Entity extraction asks a language model to read a chunk and list the entities (tools, people, concepts) and the relations between them. The output becomes nodes and edges in a [[Knowledge Graphs|knowledge graph]].

Good practice:
- ask for a fixed JSON schema and validate it;
- keep a pointer from every entity to the chunk it came from, so a claim can be checked;
- merge duplicates ("Neo4j", "neo4j db") with a normalisation step.

Risk: the model can invent an entity or a relation, a form of [[LLM Hallucination]]. Extracted edges should be marked as less certain than structural links, see [[Wikilink Graph]].

Extraction is the most expensive part of [[GraphRAG]] indexing, since it needs one model call per chunk.

#rag/graph
