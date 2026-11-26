---
tags: [rag, indexing, embeddings]
---
# Embedding Models

Embedding models differ in language coverage, vector size, maximum input length and speed.

What to check before choosing:
- **Language**: a multilingual model is needed if notes mix languages.
- **Input length**: texts longer than the limit are cut, so match it to your [[Chunking]] size.
- **Prefixes**: some models expect different prefixes for queries and passages. Forgetting them lowers quality.
- **Cost and speed**: a small local model is often enough for a personal vault.

Do not trust a leaderboard alone. Build a small [[Golden Datasets|golden dataset]] from your own notes and measure [[Recall at k]] for two or three candidates.

The vectors are stored in a [[Vector Databases|vector database]]. See [[Embeddings]] for the basic idea.

#rag/indexing
