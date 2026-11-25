"""Hidden links (REQ-32, ADR-021): remove a seeded 10% of note-to-note wikilinks, keep them as ground truth.

Each removed link keeps its words (the alias, or the bare note name), so the text still reads the same; only
the edge disappears. The query for a hidden link is the paragraph that contained it, after the removal.
"""

import random
import re
from dataclasses import dataclass

from researchcore.vault.parser import Link, link_spans
from researchcore.vault.resolver import LinkResolver

_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")


@dataclass(frozen=True)
class HiddenLink:
    source: str
    target: str
    query: str


@dataclass(frozen=True)
class HiddenLinkSet:
    seed: int
    fraction: float
    links: list[HiddenLink]
    notes: dict[str, str]  # the whole vault copy, with the chosen links turned into plain words


def _words(link: Link) -> str:
    return link.alias or link.target.rsplit("/", 1)[-1].removesuffix(".md")


def _paragraph(text: str, at: int) -> tuple[int, int]:
    starts = [0] + [m.end() for m in _PARAGRAPH_BREAK.finditer(text) if m.end() <= at]
    ends = [m.start() for m in _PARAGRAPH_BREAK.finditer(text) if m.start() >= at] + [len(text)]
    return starts[-1], ends[0]


def _plain(text: str, removed: list[tuple[int, int, Link]], lo: int, hi: int) -> str:
    """text[lo:hi] with every removed link replaced by its words."""
    out, cursor = [], lo
    for s, e, link in removed:
        if lo <= s and e <= hi:
            out += [text[cursor:s], _words(link)]
            cursor = e
    return "".join(out) + text[cursor:hi]


def hide_links(notes: dict[str, str], fraction: float = 0.1, seed: int = 13) -> HiddenLinkSet:
    resolver = LinkResolver(sorted(notes))
    spans: dict[str, list[tuple[int, int, Link, str]]] = {}
    for source, text in notes.items():
        for start, end, link in link_spans(text):
            target = None if link.embed else resolver.resolve(link.target, source)
            if target and target != source:
                spans.setdefault(source, []).append((start, end, link, target))
    candidates = sorted({(source, target) for source, found in spans.items() for *_, target in found})
    chosen = sorted(random.Random(seed).sample(candidates, round(fraction * len(candidates))))

    hidden = dict(notes)
    links = []
    by_source: dict[str, set[str]] = {}
    for source, target in chosen:
        by_source.setdefault(source, set()).add(target)
    for source, targets in by_source.items():
        text = notes[source]
        removed = [(s, e, link) for s, e, link, t in spans[source] if t in targets]
        hidden[source] = _plain(text, removed, 0, len(text))
        for target in sorted(targets):
            first = next(s for s, _, _, t in spans[source] if t == target)
            links.append(HiddenLink(source, target, _plain(text, removed, *_paragraph(text, first)).strip()))
    return HiddenLinkSet(seed=seed, fraction=fraction, links=links, notes=hidden)
