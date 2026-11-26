---
tags: [rag, graph, rag/graph]
aliases: [KG]
---
# Knowledge Graphs

A knowledge graph stores facts as nodes and relationships: (Neo4j) -[:IS_A]-> (graph database). It makes connections explicit, so a query can follow them.

Two sources of edges:
- **Structural**: links that already exist, such as the wikilinks between notes. They are exact and cheap, see [[Wikilink Graph]].
- **Extracted**: entities and relations found by a language model, see [[Entity Extraction]]. They add concepts but can contain errors.

Graphs are queried with a graph language such as Cypher. A model can write the query, see [[Text2Cypher]].

Graphs help questions that depend on connections, for example [[Multi-hop Questions]]. The indexing steps are in [[GraphRAG#Indexing phase]].

#rag/graph
