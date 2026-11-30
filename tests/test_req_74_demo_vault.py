"""REQ-74: the demo vault, through the real parser, resolver and index policy (the seam of GRA-006 T4)."""
from pathlib import Path
from typing import NamedTuple

import pytest

from researchadapters.fs_vault import FsVault
from researchcore.vault import IndexPolicy, Link, LinkResolver, parse_note

VAULT = Path("demo/vault")
OUTPUT = "99 - Research Agent"                                        # RESEARCH_OUTPUT_DIR in .env.demo
POLICY = IndexPolicy(exclude_folders=(".obsidian", "_private"))       # what .env.demo's VAULT_EXCLUDE says

PRIVATE_NOTE = "08 Inbox/Job Interview Prep.md"
ORPHAN = "08 Inbox/Cache Warmup Idea.md"
UNRESOLVED = ("02 Indexing/Chunking.md", "Late Chunking")
LINK_TO_EXCLUDED = ("01 Foundations/RAG Study Plan.md", "Journal 2026")
HIDDEN_PAIR = ("03 Retrieval/Reciprocal Rank Fusion.md", "03 Retrieval/Hybrid Search.md")
CONTRADICTED = ("03 Retrieval/BM25.md", "BM25 needs a GPU to be fast")


class Edge(NamedTuple):
    src: str
    link: Link
    kind: str           # what `LinkResolver.classify` says: note | folder | attachment | excluded | missing
    path: str | None


@pytest.fixture(scope="module")
def vault():
    reader = FsVault(VAULT, exclude=(".obsidian", OUTPUT))   # approved demo notes: generated, gitignored
    texts = {path: reader.read(path) for path in reader.list_notes()}
    parsed = {path: parse_note(text, path) for path, text in texts.items()}
    indexable = sorted(p for p, n in parsed.items() if POLICY.is_indexable(p, n.tags))
    excluded = sorted(set(parsed) - set(indexable))
    resolver = LinkResolver(indexable, excluded=excluded)
    edges = [Edge(src, link, *resolver.classify(link.target, src)) for src in indexable
             for link in parsed[src].links]
    return {"texts": texts, "parsed": parsed, "indexable": indexable, "excluded": excluded, "edges": edges}


def _targets(vault, source: str) -> set[str]:
    """Indexable notes that `source` links to."""
    return {e.path for e in vault["edges"] if e.src == source and e.kind == "note"}


def test_req_74_vault_holds_30_to_50_notes_of_80_to_300_words(vault):
    assert 30 <= len(vault["texts"]) <= 50
    counts = {path: len(text.split()) for path, text in vault["texts"].items()}
    outside = {p: n for p, n in counts.items() if not 80 <= n <= 300}
    assert not outside, outside


def test_req_74_excluded_folder_holds_notes_and_only_the_planted_private_note_is_skipped_outside_it(vault):
    in_folder = [p for p in vault["excluded"] if p.startswith("_private/")]
    assert in_folder
    assert sorted(set(vault["excluded"]) - set(in_folder)) == [PRIVATE_NOTE]
    assert "private" in vault["parsed"][PRIVATE_NOTE].tags


def test_req_74_exactly_one_orphan_among_the_indexable_notes(vault):
    linked = {t for src in vault["indexable"] for t in _targets(vault, src) - {src}}
    no_incoming = set(vault["indexable"]) - linked       # what `Neo4jGraphQuery.orphans` lists
    no_outgoing = {p for p in vault["indexable"] if not _targets(vault, p) - {p}}
    assert no_incoming == {ORPHAN}
    assert no_incoming & no_outgoing == {ORPHAN}


def test_req_74_exactly_one_unresolved_link_and_it_is_the_planted_one(vault):
    assert [(e.src, e.link.target) for e in vault["edges"] if e.kind == "missing"] == [UNRESOLVED]


def test_req_74_one_indexed_note_links_into_the_excluded_folder_and_every_other_link_is_a_note(vault):
    excluded = [e for e in vault["edges"] if e.kind == "excluded"]
    assert [(e.src, e.link.target) for e in excluded] == [LINK_TO_EXCLUDED]
    assert excluded[0].path.startswith("_private/")
    others = {e.kind for e in vault["edges"] if e.kind not in ("missing", "excluded")}
    assert others == {"note"}


def test_req_74_links_with_a_heading_point_at_a_heading_that_exists(vault):
    with_heading = [e for e in vault["edges"] if e.kind == "note" and e.link.heading]
    assert with_heading
    for e in with_heading:
        titles = {text.lower() for _, text in vault["parsed"][e.path].headings}
        assert e.link.heading.lower() in titles, f"{e.src}: [[{e.path}#{e.link.heading}]]"


def test_req_74_hidden_link_pair_is_related_but_not_linked_in_either_direction(vault):
    a, b = HIDDEN_PAIR
    assert {a, b} <= set(vault["indexable"])
    assert b not in _targets(vault, a) and a not in _targets(vault, b)


def test_req_74_contradicted_claim_is_stated_plainly_in_its_note(vault):
    path, claim = CONTRADICTED
    assert claim in vault["texts"][path]


def test_req_74_vault_uses_obsidian_features_and_the_parser_ignores_links_in_code(vault):
    parsed, links = vault["parsed"], [e.link for e in vault["edges"]]
    assert any(t.startswith("rag/") for n in parsed.values() for t in n.tags)       # a nested tag
    assert any(n.frontmatter.get("aliases") for n in parsed.values())
    assert any(link.alias for link in links) and any(link.heading for link in links)
    assert any(link.embed and link.heading for link in links)
    in_code = [p for p, n in parsed.items() if n.code_blocks]
    assert any("[[Fake Link]]" in vault["texts"][p] for p in in_code)
    assert all("Fake Link" not in link.target for link in links)
    assert f"{VAULT.as_posix()}/{OUTPUT}/" in Path(".gitignore").read_text("utf-8").splitlines()
