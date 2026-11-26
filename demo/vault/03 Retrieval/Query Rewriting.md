---
tags: [rag, retrieval, rag/retrieval]
---
# Query Rewriting

Users write short, vague or context-dependent questions. Query rewriting uses a language model to turn them into better search queries before retrieval.

Common rewrites:
- **Standalone**: "and what about the second one?" becomes a full question using the chat history.
- **Expansion**: add synonyms and related terms.
- **Decomposition**: split a complex question into sub-questions, useful for [[Multi-hop Questions]].
- **Hypothetical answer**: see [[HyDE]].

Risks: a rewrite can drift from the original intent, and it adds latency and cost. Keep the original question too, and search with both when in doubt.

Rewriting improves the input of [[Dense Retrieval]] and of keyword search alike. Check that it helps with a [[Golden Datasets|golden dataset]] before keeping it.

#rag/retrieval
