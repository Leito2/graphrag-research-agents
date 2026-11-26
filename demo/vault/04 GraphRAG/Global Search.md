---
tags: [rag, graph, rag/graph]
---
# Global Search

Global search answers broad questions such as "what are the main themes in my notes?". Chunk search cannot do this, since no single passage contains the answer.

Method, in a map-reduce style:
1. Take the summaries of the [[Community Detection|communities]] built at indexing time.
2. Ask the model for a partial answer from each summary.
3. Combine the partial answers into one final answer.

Strength: it sees the whole collection. Weakness: it is expensive, and the summaries must be rebuilt when many notes change, so they can become stale.

Use it with care, because a summary can hide details. Details are the job of [[Local Search]]. Both belong to [[GraphRAG]].

#rag/graph
