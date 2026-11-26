---
tags: [rag, agents, rag/agents]
---
# Human in the Loop

Human in the loop means a person approves a step before it takes effect. In a research agent the most important approval is before anything is written back to the vault.

What the reviewer should see:
- the draft note with a [[Citations|citation]] for each claim;
- the evidence behind each citation;
- open warnings, for example claims that web sources contradict.

The approval is a real pause: the state of the work is saved, the process can stop, and it resumes later when the person answers. The decision must not be made by a model.

Reasons to keep it: a faithful-looking draft can still be wrong, and writes to a personal vault are hard to undo. It limits the damage of mistakes made by an [[Agentic RAG]] system.

#rag/agents
