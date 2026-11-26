---
tags: [rag, retrieval]
---
# Cross-Encoders

A cross-encoder reads the question and a chunk as one input and outputs a relevance score. Because the two texts attend to each other, it is more accurate than comparing two separate vectors.

The price is speed. A bi-encoder, used for [[Dense Retrieval]], embeds each chunk once in advance. A cross-encoder must run once per question and chunk pair, so it cannot scan a whole collection.

That is why it is used for [[Reranking]]: a cheap method selects candidates, and the cross-encoder orders only those.

Practical advice:
- rerank 20 to 100 candidates, not thousands;
- measure the gain with [[Recall at k]] and a [[Golden Datasets|golden dataset]], not by feel;
- cache scores for repeated questions.

#rag/retrieval
