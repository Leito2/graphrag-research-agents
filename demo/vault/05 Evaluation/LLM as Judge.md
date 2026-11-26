---
tags: [rag, evaluation, rag/eval]
---
# LLM as Judge

An LLM judge is a language model that scores another model's output against a rubric, for example "is every claim supported by the passages?". It makes [[Faithfulness]] cheap to measure at scale.

Known weaknesses:
- it prefers longer and more confident answers;
- it can favour answers written by the same model family;
- scores change with the wording of the rubric.

Mitigations:
- use a different model as judge than as generator;
- give a clear rubric and ask for a short reason before the score;
- compare judge scores with human scores on a small sample from the [[Golden Datasets|golden dataset]];
- run each judgement more than once and look at the spread.

Treat the score as a signal, not as proof.

#rag/eval
