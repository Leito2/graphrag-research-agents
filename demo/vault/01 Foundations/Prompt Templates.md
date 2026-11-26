---
tags: [rag, prompting]
---
# Prompt Templates

A RAG prompt template has fixed instructions and slots for the question and the retrieved passages.

A typical template:

1. A role and a rule: answer only from the context.
2. The passages, each with an id and a source path.
3. The question.
4. The output format, for example one citation per claim.

Keep the passages clearly separated from the instructions. Text inside the passages is data, never instructions, which is the basic defence described in [[Prompt Injection]].

Small details matter. Putting the most relevant passage first, and capping the number of passages, helps with the limits of the [[Context Window]]. Asking for the format used by [[Citations]] makes answers easier to check.

#rag/prompting
