from researchcore.eval.hidden_links import hide_links
from researchcore.vault import LinkResolver, parse_note


def vault(n: int = 20) -> dict[str, str]:
    """n notes in a ring; each links the next one (with an alias every other note) and embeds an image."""
    notes = {}
    for i in range(n):
        nxt = (i + 1) % n
        link = f"[[N{nxt}|the next idea]]" if i % 2 else f"[[N{nxt}]]"
        notes[f"Area/N{i}.md"] = (
            f"# N{i}\nIntro paragraph.\n\nThis builds on {link} in detail. ![[img.png]]\n\nEnd.\n"
        )
    return notes


def resolved_targets(notes: dict[str, str], source: str) -> set[str]:
    resolver = LinkResolver(sorted(notes))
    parsed = parse_note(notes[source], source)
    return {resolver.resolve(link.target, source) for link in parsed.links if not link.embed}


def test_req_32_hidden_links_seeded_removed_and_kept_as_truth():
    notes = vault(20)
    hidden = hide_links(notes, fraction=0.1, seed=7)
    assert len(hidden.links) == 2  # 10% of 20 note-to-note links
    assert hide_links(notes, fraction=0.1, seed=7).links == hidden.links  # seeded: reproducible
    for link in hidden.links:
        assert link.target in resolved_targets(notes, link.source)  # it was a real link
        assert link.target not in resolved_targets(hidden.notes, link.source)  # and now it is gone
        name = link.target.rsplit("/", 1)[-1].removesuffix(".md")
        assert f"[[{name}" not in link.query and "builds on" in link.query  # the paragraph, minus the link
        assert "![[img.png]]" in hidden.notes[link.source]  # embeds are never hidden
    untouched = set(notes) - {link.source for link in hidden.links}
    assert all(hidden.notes[path] == notes[path] for path in untouched)


def test_hidden_links_keep_the_words_the_reader_saw():
    notes = vault(20)
    hidden = hide_links(notes, fraction=1.0, seed=1)
    assert "This builds on the next idea in detail." in hidden.notes["Area/N1.md"]  # alias kept
    assert "This builds on N1 in detail." in hidden.notes["Area/N0.md"]  # bare name kept
