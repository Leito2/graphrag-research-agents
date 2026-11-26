---
tags: [rag, retrieval, rag/retrieval]
---
# Reciprocal Rank Fusion

Reciprocal Rank Fusion (RRF) merges several ranked lists into one without using their raw scores. Each result gets 1 / (k + rank) from every list that contains it, and the contributions are summed. The usual value of k is 60.

Example: a chunk ranked 1st by one retriever and 3rd by another receives 1/61 + 1/63.

Why people like it:
- it needs no score normalisation, which is hard when the scores come from different methods;
- a result found by several retrievers rises naturally;
- it has almost no parameters to tune.

It combines lists from [[BM25]] and [[Dense Retrieval]], and its output can feed [[Reranking]]. The merged list is only as good as its inputs: if every retriever misses a chunk, fusion cannot recover it.

#rag/retrieval
