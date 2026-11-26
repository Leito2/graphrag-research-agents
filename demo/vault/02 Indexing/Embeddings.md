---
tags: [rag, indexing, embeddings]
aliases: [Vector Embeddings]
---
# Embeddings

An embedding is a list of numbers, a vector, that represents the meaning of a text. Texts with similar meaning get vectors that point in similar directions.

Retrieval compares the vector of the question with the vectors of the chunks, usually with cosine similarity. The closest chunks are returned.

Points to remember:
- The same model must embed both the documents and the questions.
- Changing the model means re-embedding everything.
- Vector size (dimension) affects storage and speed.

Which model to pick is covered in [[Embedding Models]]. Vectors live in a [[Vector Databases|vector database]], which answers nearest-neighbour queries quickly, often with [[HNSW]].

Embeddings capture meaning, but they can miss exact names and rare words. That is the gap [[BM25]] fills in [[Hybrid Search]].

#rag/indexing
