---
tags: [rag, indexing]
---
# HNSW

HNSW (Hierarchical Navigable Small World) is the most common index for approximate nearest-neighbour search in a [[Vector Databases|vector database]].

It builds a multi-layer graph. Upper layers have few nodes and long links, lower layers have many nodes and short links. A search starts at the top, jumps close to the target, then walks down layer by layer.

Parameters you will meet:
- `M`: links per node. Higher gives better recall and uses more memory.
- `efConstruction`: effort while building the index.
- `efSearch`: effort while searching. Higher is slower and more exact.

The result is approximate: a true neighbour can be missed. That is why [[Recall at k]] should be measured against an exact search on a sample.

HNSW indexes [[Embeddings]]. It is unrelated to a [[Knowledge Graphs|knowledge graph]], although both use the word graph.

#rag/indexing
