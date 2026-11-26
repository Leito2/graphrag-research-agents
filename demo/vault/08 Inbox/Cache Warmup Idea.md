---
tags: [rag, idea]
---
# Cache Warmup Idea

A loose idea that I have not connected to anything yet.

When the system starts, it could run the twenty most common questions once, so the first real question does not pay for loading the embedding model and opening database connections. The results would sit in a small cache with a short time to live.

Open points:
- which questions count as common, and where would the list come from?
- how long may a cached answer stay valid when notes change?
- is the saving big enough to be worth the extra moving part?

Decision for now: do nothing until the slow first request is measured.

#idea
