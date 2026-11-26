---
tags: [rag, graph, rag/graph, obsidian]
---
# Wikilink Graph

An Obsidian vault is already a graph. Every `[[wikilink]]` is an edge from one note to another. Reading these links needs no language model, only a parser, so the structure is exact and repeatable.

What the parser must handle:
- aliases: `[[Note|text]]`;
- headings: `[[Note#Heading]]`;
- embeds: `![[Note]]`;
- links inside code blocks, which must be ignored.

Useful questions this graph answers without any model:
- **Orphans**: notes with no links in or out.
- **Gaps**: links to a note that does not exist.
- **Hubs**: notes with many links.

A link missing between two related notes is a hidden link, and finding such pairs is what [[GraphRAG]] and similarity search can help with. See [[Knowledge Graphs]] for the wider picture.

#rag/graph #obsidian
