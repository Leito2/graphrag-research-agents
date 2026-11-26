---
tags: [rag, graph, rag/graph]
---
# Local Search

Local search answers a specific question by starting at the entities it mentions and expanding outwards.

Steps:
1. Find the entities or notes closest to the question, using vectors from [[Dense Retrieval]].
2. Walk the graph one or two hops to collect neighbours, relations and their source text.
3. Rank and trim the collected material to fit the [[Context Window]].
4. Ask the model to answer with [[Citations]].

It is the right tool for questions like "how does note A relate to note B?". For a question about the whole collection, use [[Global Search]] instead.

The quality depends on the graph built by [[Entity Extraction]] and on how many hops are allowed. Too many hops bring noise. The method is part of [[GraphRAG]].

#rag/graph
