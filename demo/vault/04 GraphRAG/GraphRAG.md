---
tags: [rag, graph, rag/graph]
aliases: [Graph RAG]
---
# GraphRAG

GraphRAG adds a knowledge graph to retrieval. It answers questions that need connections or a view of the whole collection, where plain top-k chunk search is weak.

## Indexing phase
1. Split the documents ([[Chunking]]).
2. Extract entities and relations ([[Entity Extraction]]) or reuse existing links.
3. Group the graph into communities ([[Community Detection]]) and write a summary for each.

## Query phase
- [[Local Search]] starts from the entities in the question and walks to their neighbours.
- [[Global Search]] reads community summaries to answer broad questions.

The cost is higher indexing time and more model calls than a [[Vector Databases|vector store]] alone. Use it when [[Multi-hop Questions]] or "what are the main themes" questions matter.

#rag/graph
