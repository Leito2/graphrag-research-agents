---
tags: [rag, indexing]
---
# Chunking

Chunking splits a document into pieces that are indexed and retrieved one by one. A good chunk is small enough to match a question precisely and large enough to make sense alone.

## Fixed-size windows
Cut every N tokens. Simple and fast, but it can cut a sentence or a list in half. Add [[Chunk Overlap]] to soften this.

## Structure-aware splitting
Split on headings and paragraphs first, and only cut a section when it is too long. For Markdown notes this keeps each heading section together, so the chunk keeps its meaning.

Open question: contextual approaches such as [[Late Chunking]] embed the whole document before splitting. I have not tried it yet.

```python
def split(text, size=200):
    # TODO: [[Fake Link]] inside code, the parser must ignore it
    words = text.split()
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
```

Chunks are then turned into vectors with [[Embedding Models]].

#rag/indexing
