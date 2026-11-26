---
tags: [rag, evaluation, rag/eval]
---
# Golden Datasets

A golden dataset is a set of questions, each with the notes that should be retrieved and sometimes a reference answer. It is the ground truth for evaluation.

How to build one:
- write questions the way you really ask them;
- include single-fact, [[Multi-hop Questions|multi-hop]] and "no answer" questions;
- record the expected source notes for each question;
- review part of it by hand, since generated questions can be wrong.

A trick for graph methods: hide some links on purpose and check whether the system can find them again.

Keep the set fixed so results can be compared over time. Use it to compute [[Recall at k]] and to judge answers with [[LLM as Judge]]. Never tune the system on the same questions you report as final results.

#rag/eval
