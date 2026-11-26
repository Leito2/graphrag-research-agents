---
tags: [rag, indexing, rag/retrieval]
---
# Metadata Filtering

Metadata filtering limits a search to chunks whose attributes match, for example a folder, a tag or a date. The filter runs together with the vector search, so only allowed chunks are scored.

Uses:
- Search only inside one course or topic.
- Hide notes that must not be retrieved, which links to [[Access Control]].
- Prefer recent sources when freshness matters.

Be careful with filters that are too strict. If the filter removes every relevant chunk, retrieval returns weak matches and the model may [[LLM Hallucination|hallucinate]].

Filters are applied inside the [[Vector Databases|vector database]]. Filtering after the search ("post-filtering") can leave fewer results than requested.

#rag/retrieval
