---
tags: [rag, indexing]
---
# Vector Databases

A vector database stores [[Embeddings|embeddings]] and finds the nearest ones to a query vector. Most also store the original text and metadata next to each vector.

Main features to compare:
- the index type, for example [[HNSW]] for fast approximate search;
- [[Metadata Filtering]], to restrict a search by folder, tag or date;
- how updates and deletes are handled when notes change;
- whether it can run locally.

Some graph databases now include a vector index, which lets one system hold both the links between notes and the vectors, a pattern used in [[GraphRAG]].

A vector store alone only knows similarity. It does not know that one note links to another, so graph methods add that structure.

#rag/indexing
