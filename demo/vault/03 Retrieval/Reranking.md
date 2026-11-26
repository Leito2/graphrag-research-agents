---
tags: [rag, retrieval, rag/retrieval]
---
# Reranking

Reranking is a second pass. A fast first stage returns many candidates, for example 50. A slower and more accurate model then re-orders them, and only the best 5 to 10 go into the prompt.

Typical rerankers are [[Cross-Encoders]], which read the question and one chunk together. Some systems use a language model as the reranker.

Why it helps:
- the first stage is tuned for recall, the reranker for precision;
- fewer, better passages fit the [[Context Window]];
- weak or near-duplicate chunks are dropped.

When candidates come from several retrievers, their lists can be combined first, for example with [[Reciprocal Rank Fusion]].

Cost: one model call per candidate, so keep the candidate list short.

#rag/retrieval
