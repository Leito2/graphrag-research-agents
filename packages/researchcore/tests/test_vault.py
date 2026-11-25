from researchcore.vault import parse_note

NL = chr(10)

NOTE = """---
tags: [rag, graphs]
aliases: [GraphRAG intro]
---
# 🎯 Welcome — GraphRAG

See [[06 - Large Language Models/13 - vLLM and Advanced RAG/04 - GraphRAG|the GraphRAG note]] and
[[Neo4j#Cypher basics]]. Diagram: ![[graph.png]] #knowledge-graph #rag/advanced

```python
x = "[[not a link]]"  # tags in code are ignored: #nope
```
Inline `[[also not a link]]` and a heading tag:
## Section #notatag
Price is #1 in a list? No: issue #42 is not a tag either.
"""


def test_frontmatter_links_embeds_tags_headings():
    n = parse_note(NOTE, "06 - Large Language Models/35 - GraphRAG/00 - Welcome.md")
    assert n.title == "00 - Welcome"
    assert n.frontmatter["aliases"] == ["GraphRAG intro"]
    targets = {(lk.target, lk.heading, lk.alias, lk.embed) for lk in n.links}
    graphrag = "06 - Large Language Models/13 - vLLM and Advanced RAG/04 - GraphRAG"
    assert targets == {
        (graphrag, None, "the GraphRAG note", False),
        ("Neo4j", "Cypher basics", None, False),
        ("graph.png", None, None, True),
    }
    assert n.tags == {"rag", "graphs", "knowledge-graph", "rag/advanced"}
    assert n.headings == [(1, "🎯 Welcome — GraphRAG"), (2, "Section #notatag")]
    assert n.code_blocks == 1


def test_invalid_frontmatter_is_flagged_not_fatal():
    n = parse_note("---" + NL + "tags: [unclosed" + NL + "---" + NL + "# Title" + NL, "x.md")
    assert n.frontmatter_error and n.frontmatter == {} and n.headings == [(1, "Title")]


def test_heading_starts_point_into_the_original_text():
    text = NL.join(["---", "a: 1", "---", "intro", "```", "# not a heading", "```",
                    "## Real", "body", "### Deeper ###", ""])
    n = parse_note(text, "x.md")
    assert n.headings == [(2, "Real"), (3, "Deeper")]
    assert [text[i:i + 7] for i in n.heading_starts] == ["## Real", "### Dee"]
    assert text[n.body_start:].startswith("intro")
