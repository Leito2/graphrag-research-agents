---
tags: [rag, evaluation, rag/eval]
aliases: [recall@k]
---
# Recall at k

Recall@k asks: of the chunks or notes that should have been found, how many appear in the top k results? If a question has 2 relevant notes and 1 of them is in the top 5, recall@5 is 0.5.

Why it matters: if retrieval misses the right passage, the model cannot answer from it. Recall@k is the first number to check in a RAG system, before looking at the generated text.

Related measures:
- **Precision@k**: how many of the top k are relevant.
- **MRR**: how high the first relevant result sits.

Compute it on a [[Golden Datasets|golden dataset]] of questions with known answers. Compare each change, for example adding [[Reranking]] or switching [[Embedding Models]], on the same set. Retrieval quality is only half of the picture, [[Faithfulness]] covers the answer.

#rag/eval
