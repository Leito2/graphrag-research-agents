---
tags: [rag, retrieval, rag/retrieval]
---
# Hybrid Search

Hybrid search runs a keyword search and a vector search for the same question and merges the two result lists into one.

## Why combine sparse and dense
Keyword search ([[BM25]]) is strong on exact terms. Vector search ([[Dense Retrieval]]) is strong on meaning. Each finds relevant chunks the other misses, so the union has better recall than either one.

## Merging the lists
The scores of the two methods are not on the same scale, so they cannot simply be added. Systems either normalise the scores or work only with the rank positions of each result.

After merging, keep the top 20 to 50 candidates and send them to [[Reranking]] for the final order. [[Query Rewriting]] can also run before both searches.

#rag/retrieval
