---
tags: [rag, indexing]
---
# Chunk Overlap

Overlap repeats the last few tokens of one chunk at the start of the next. It protects ideas that sit on a boundary.

![[Chunking#Fixed-size windows]]

Trade-off:
- More overlap means fewer lost sentences at the cut.
- More overlap also means more chunks, more vectors to store and more near-duplicate results.

A common starting point is 10 to 20 percent of the chunk size. If you split by headings, as described in [[Chunking]], overlap matters less because the cuts already follow the structure of the text.

Near-duplicates can fill the top results. [[Reranking]] or a diversity step removes them.

#rag/indexing
