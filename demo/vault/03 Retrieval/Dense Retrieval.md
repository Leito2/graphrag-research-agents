---
tags: [rag, retrieval, rag/retrieval]
---
# Dense Retrieval

Dense retrieval finds chunks by comparing [[Embeddings|embedding]] vectors instead of words. The question and every chunk are mapped to the same vector space, and the nearest chunks are returned from a [[Vector Databases|vector database]].

Strengths:
- matches meaning, so "car" can find "automobile";
- works across paraphrases and, with multilingual models, across languages.

Weaknesses:
- may miss exact identifiers or rare terms;
- quality depends on the model and on how the text was cut in [[Chunking]].

Because the two methods fail in different ways, many systems run both. See [[Hybrid Search#Why combine sparse and dense]]. A second stage such as [[Reranking]] then cleans the top results.

#rag/retrieval
