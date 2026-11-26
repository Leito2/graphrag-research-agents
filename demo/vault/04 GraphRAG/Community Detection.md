---
tags: [rag, graph, rag/graph]
---
# Community Detection

Community detection groups nodes that are connected more densely to each other than to the rest of the graph. In a study vault, a community is often a topic: the notes about chunking tend to link to each other.

Common algorithms are Louvain and Leiden. Leiden gives more stable and better connected groups. Some methods build several levels, from small communities to large ones.

In [[GraphRAG]], each community gets a written summary. These summaries are what [[Global Search]] reads.

Practical points:
- the result depends on the graph, so poor edges from [[Entity Extraction]] give poor communities;
- use a fixed random seed so reruns match;
- recompute only communities whose members changed.

The input is a [[Knowledge Graphs|knowledge graph]], either structural or extracted.

#rag/graph
