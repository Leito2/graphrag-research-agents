from researchcore.indexing import build_note_graph
from researchcore.vault import LinkResolver, parse_note

NOTE = """---
tags: [ml]
---
# Intro

See [[Neo4j]] and [[Neo4j#Setup|the setup]]. Also [[06 - LLMs]], [[Ghost]] and [[Secret]].
![[diagram.png]]

## Details
More text #deep.
"""


def _graph(text=NOTE, path="06 - LLMs/18 - Graphs/Intro.md"):
    resolver = LinkResolver(["06 - LLMs/18 - Graphs/Intro.md", "06 - LLMs/Neo4j.md"],
                            attachments=["img/diagram.png"], excluded=["Private/Secret.md"])
    return build_note_graph(parse_note(text, path), text, resolver, hash="h1", mtime=12.5)


def test_note_identity_folders_tags_and_sections():
    g = _graph()
    assert (g.path, g.title, g.hash, g.mtime) == ("06 - LLMs/18 - Graphs/Intro.md", "Intro", "h1", 12.5)
    assert g.folders == ("06 - LLMs", "06 - LLMs/18 - Graphs")
    assert g.tags == ("deep", "ml")
    assert [s.heading_path for s in g.sections] == ["Intro", "Intro > Details"]
    assert g.frontmatter_error is False


def test_req_17_links_are_resolved_into_note_folder_attachment_and_gap_targets():
    links = {(link.kind, link.target, link.embed): link for link in _graph().links}
    note = links[("note", "06 - LLMs/Neo4j.md", False)]
    assert (note.target_key, note.target_name) == ("neo4j", "neo4j")
    assert ("folder", "06 - LLMs", False) in links
    assert ("attachment", "img/diagram.png", True) in links
    assert ("missing", "ghost", False) in links                       # the gap key is normalized


def test_req_17_links_to_excluded_notes_are_kept_without_their_path():
    excluded = [link for link in _graph().links if link.kind == "excluded"]
    assert [(link.target, link.target_name) for link in excluded] == [("secret", "secret")]   # no path


def test_links_keep_alias_and_heading_and_identical_links_collapse():
    aliased = [link for link in _graph().links if link.kind == "note"]
    assert {(link.alias, link.heading) for link in aliased} == {(None, None), ("the setup", "Setup")}
    text = "[[Neo4j]] again [[Neo4j]]"
    assert len([lk for lk in _graph(text).links if lk.kind == "note"]) == 1


def test_req_18_invalid_frontmatter_is_flagged_on_the_graph():
    assert _graph("---\nbad: [unclosed\n---\n# T\nbody").frontmatter_error is True
