---
tags: [rag, overview]
aliases: [RAG, Retrieval-Augmented Generation]
---
# RAG Overview

Retrieval-augmented generation (RAG) gives a language model facts it was never trained on. Instead of answering from memory, the system first looks up passages in a document collection, then asks the model to answer using only those passages.

A basic pipeline has four steps:

1. Split documents into pieces ([[Chunking]]).
2. Turn each piece into a vector ([[Embeddings|vector representations]]) and store it in a [[Vector Databases|vector store]].
3. At question time, fetch the best matching pieces ([[Dense Retrieval]], [[BM25]] or both).
4. Put them into a prompt ([[Prompt Templates]]) and let the model answer.

The main reason to use RAG is to reduce [[LLM Hallucination]] and to keep answers up to date without retraining. The main risk is that bad retrieval gives confident but wrong answers.

#rag/overview

See [[RAG Study Plan]] for the order in which I am learning the topics.
