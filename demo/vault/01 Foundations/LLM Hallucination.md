---
tags: [rag, llm]
---
# LLM Hallucination

A hallucination is a fluent answer that is not supported by facts. Language models predict likely text, not true text, so when they lack knowledge they still produce something that sounds right.

Common causes:
- the fact was rare or absent in the training data;
- the fact changed after the training cutoff;
- the prompt asked for details the model cannot know, such as private company data.

RAG reduces the problem by supplying evidence, but it does not remove it. The model can still ignore the passages, mix two of them wrongly, or fill gaps with guesses. That is why systems measure [[Faithfulness]] and ask the model to add [[Citations]].

A good habit is to allow the answer "insufficient evidence" when retrieval returns nothing relevant. See also [[Grounding]].

#rag/risk
