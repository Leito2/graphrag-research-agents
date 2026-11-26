---
tags: [rag, retrieval, rag/retrieval]
---
# Multi-hop Questions

A multi-hop question needs facts from several documents that are connected. Example: "Which database does the tool mentioned in my chunking note use for vectors?" One passage names the tool, another names the database.

Plain top-k retrieval often fails here, because no single chunk contains both facts and the second fact is not similar to the question.

Approaches:
- break the question into steps with [[Query Rewriting]] and retrieve again after each step;
- follow links between notes, which is what [[GraphRAG]] does;
- let an agent decide what to search next, see [[Agentic RAG]].

Evaluate these questions separately in a [[Golden Datasets|golden dataset]], since their scores are lower than for single-fact questions.

#rag/retrieval
