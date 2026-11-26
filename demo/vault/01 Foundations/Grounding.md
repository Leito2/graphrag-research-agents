---
tags: [rag, llm]
---
# Grounding

An answer is grounded when every statement in it can be traced to a source passage. Grounding is the goal of RAG, and [[Faithfulness]] is the way to measure it.

Practical ways to improve grounding:
- Tell the model in the prompt to use only the provided passages ([[Prompt Templates]]).
- Ask for a [[Citations|citation]] after each claim.
- Reject answers whose claims cannot be matched to a passage.
- Return "insufficient evidence" instead of guessing.

Grounding also has a security side. If the sources are untrusted web pages, a grounded answer can still be wrong or manipulated, see [[Prompt Injection]].

A grounded answer is not automatically a correct answer: it is only as good as the sources it points to.

#rag/safety
