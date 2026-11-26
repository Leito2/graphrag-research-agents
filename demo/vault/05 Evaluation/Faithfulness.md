---
tags: [rag, evaluation, rag/eval]
---
# Faithfulness

Faithfulness measures whether an answer is supported by the retrieved passages. A faithful answer says nothing that the evidence does not say.

## Claim checking
1. Split the answer into single claims.
2. For each claim, look for a passage that supports it.
3. The score is the share of claims that are supported.

Claim checking can be done by a model, see [[LLM as Judge]]. Unsupported claims are the ones to inspect first.

A faithful answer can still be wrong if the passage itself is wrong or out of date, so faithfulness is not the same as truth. It also does not tell you whether retrieval found the best passage, which is measured by [[Recall at k]].

Low faithfulness is a sign of [[LLM Hallucination]]. Good [[Grounding]] practices raise it.

#rag/eval
