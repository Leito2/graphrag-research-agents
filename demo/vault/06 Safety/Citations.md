---
tags: [rag, safety, rag/safety]
---
# Citations

A citation points from a claim in the answer to the passage that supports it, for example the note path and the section heading. Citations let a reader verify the answer and let a program check it.

Good citations are:
- **specific**: the exact chunk, not just the document;
- **verifiable**: the text can be fetched again, for example by a content hash;
- **required**: a claim without evidence is removed or the answer becomes "insufficient evidence".

Automatic checking follows the steps in [[Faithfulness#Claim checking]]. Citations also support [[Grounding]], and they help a person decide quickly whether to trust the answer.

Limits: a model can attach a real citation to a claim the passage does not support. A citation shows where the model looked, not that it read correctly.

#rag/safety
