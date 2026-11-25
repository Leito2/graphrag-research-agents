"""Markdown of a research note and its file name (REQ-55, REQ-08). Pure: the writer port does the I/O."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from researchcore.research.contracts import Citation, Evidence, ResearchNote, ResearchState

_SLUG_MAX = 60


def date_of(state: ResearchState) -> str:
    """`YYYY-MM-DD` of the thread's start (`created_at` is ISO-8601)."""
    return state.created_at[:10]


def filename(note: ResearchNote, date: str) -> str:
    """`YYYY-MM-DD <slug>.md`; the slug keeps Unicode letters and digits (Spanish questions)."""
    slug = re.sub(r"[^\w -]", "", note.question.lower())
    slug = re.sub(r" +", " ", slug).strip()[:_SLUG_MAX].strip() or "research"
    return f"{date} {slug}.md"


_SECTIONS = (
    ("known", "You already know"),
    ("new", "New"),
    ("contradicts", "Contradicts your notes"),
)


def render(note: ResearchNote, state: ResearchState) -> str:
    """Frontmatter, one paragraph per claim with its citations, then removed claims and suggested edits.

    A `deep-research` note groups the claims in sections (REQ-66) and lists the dropped web pages.
    """
    evidence = {e.id: e for e in state.evidence}
    deep = note.mode == "deep-research"

    def paragraph(citation: Citation) -> str:
        links = " ".join(_link(evidence[i]) for i in citation.evidence_ids if i in evidence)
        return f"{citation.claim} {links}".strip()

    front = {
        "question": note.question,
        "mode": note.mode,
        "date": date_of(state),
        "thread_id": state.thread_id,
        "confidence": note.confidence,
        "models": state.models,
        "retrieval_mode": state.retrieval_mode,
    }
    if deep:
        front |= {"search_providers": state.search_providers, "degraded_providers": state.degraded_providers}
    front["tags"] = ["research-agent"]
    parts = ["---\n" + yaml.safe_dump(front, allow_unicode=True, sort_keys=False) + "---", f"# {note.title}"]
    if note.body is None:
        parts.append("insufficient evidence")
    if deep:
        for key, heading in _SECTIONS:
            claims = [c for c in note.citations if (c.section or "known") == key]
            if claims:
                parts += [f"## {heading}", *map(paragraph, claims)]
        if state.dropped:
            dropped = "\n".join(f"- {d.url} — {d.reason}" for d in state.dropped)
            parts.append(f"## Dropped pages\n\n{dropped}")
    else:
        parts += map(paragraph, note.citations)
    if note.removed_claims:
        removed = "\n".join(f"- {r.claim} — {r.reason}" for r in note.removed_claims)
        parts.append(f"## Removed claims\n\n{removed}")
    if note.suggested_edits:
        edits = "\n".join(f"- {e}" for e in note.suggested_edits)
        parts.append(f"## Suggested edits\n\n{edits}")
    return "\n\n".join(parts) + "\n"


def _link(evidence: Evidence) -> str:
    """`[[note#Heading]]`, or `[[note]]` without a heading; community evidence stays plain text.

    Web evidence is `[title](url)`; the URL is the title when the page had none.
    """
    if evidence.source == "web":
        title = " ".join(evidence.title.split()).replace("]", "\\]") or evidence.locator
        return f"[{title}]({evidence.locator.replace(' ', '%20').replace(')', '%29')})"
    if evidence.locator.startswith("community:"):
        return evidence.locator
    path, _, heading = evidence.locator.partition("#")
    target = path.removesuffix(".md")
    if heading:
        target += "#" + heading.replace(" > ", "#")
    return f"[[{target}]]"
