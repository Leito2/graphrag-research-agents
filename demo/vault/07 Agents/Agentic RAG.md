---
tags: [rag, agents, rag/agents]
---
# Agentic RAG

In agentic RAG, a program (an agent) decides how to search instead of running one fixed retrieval step. It can rewrite the question, call several tools, read the results and search again until it has enough evidence.

Typical loop:
1. Plan the sub-questions ([[Query Rewriting]]).
2. Retrieve evidence with [[Tool Use|tools]].
3. Check the evidence and the draft answer.
4. Search again or stop, then ask a person for approval ([[Human in the Loop]]).

It helps with [[Multi-hop Questions]] and with questions that need the web as well as the notes.

Costs: more model calls, more latency and more ways to fail. Web pages read by the agent are a channel for [[Prompt Injection#Indirect injection]]. Always set a maximum number of iterations.

#rag/agents
