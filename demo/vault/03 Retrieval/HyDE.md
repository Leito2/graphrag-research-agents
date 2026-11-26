---
tags: [rag, retrieval, rag/retrieval]
---
# HyDE

HyDE (Hypothetical Document Embeddings) first asks a language model to write a fake answer to the question. The fake answer is then embedded, and its vector is used to search.

Why it can work: a short question and a long passage live in different places in vector space. A made-up answer looks more like the real passage, so its [[Embeddings|embedding]] lands nearer to it.

The fake answer may contain wrong facts. That is fine, because only its vector is used and it is never shown to the user. Still, a very wrong guess can pull retrieval in the wrong direction, a form of [[LLM Hallucination]] inside the search.

HyDE is one kind of [[Query Rewriting]]. It adds one model call per question, so use it when [[Dense Retrieval]] struggles with short queries.

#rag/retrieval
