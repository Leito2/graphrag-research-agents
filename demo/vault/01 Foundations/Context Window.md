---
tags: [rag, llm]
---
# Context Window

The context window is the maximum number of tokens a model can read in one request, including the prompt, the retrieved passages and the answer.

Why it matters for RAG:
- You cannot paste a whole library into the prompt, so retrieval must select a small set of passages.
- Long contexts cost more and are slower.
- Models often use information in the middle of a long context worse than information at the start or end.

This is the practical reason for [[Chunking]]: pieces must be small enough that several fit into the window with room left for the answer. It is also why [[Reranking]] helps, since it keeps only the best few passages instead of filling the window with weak ones.

A bigger window does not replace retrieval. It only moves the limit.

#rag/overview
