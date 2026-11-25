"""Markdown of a research note and its file name (REQ-55, REQ-08). Pure: the writer port does the I/O."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from researchcore.research.contracts import Evidence, ResearchNote, ResearchState

_SLUG_MAX = 60


def date_of(state: ResearchState) -> str:
    """`YYYY-MM-DD` of the thread's start (`created_at` is ISO-8601)."""
    return state.created_at[:10]


def filename(note: ResearchNote, date: str) -> str:
    """`YYYY-MM-DD <slug>.md`; the slug keeps Unicode letters and digits (Spanish questions)."""
    slug = re.sub(r"[^\w -]", "", note.question.lower())
    slug = re.sub(r" +", " ", slug).strip()[:_SLUG_MAX].strip() or "research"
    return f"{date} {slug}.md"


def render(note: ResearchNote, state: ResearchState) -> str:
    """Frontmatter, one paragraph per claim with its citations, then removed claims and suggested edits."""
    evidence = {e.id: e for e in state.evidence}
    front = {
        "question": note.question,
        "mode": note.mode,
        "date": date_of(state),
        "thread_id": state.thread_id,
        "confidence": note.confidence,
        "models": state.models,
        "retrieval_mode": state.retrieval_mode,
        "tags": ["research-agent"],
    }
    parts = ["---\n" + yaml.safe_dump(front, allow_unicode=True, sort_keys=False) + "---", f"# {note.title}"]
    if note.body is None:
        parts.append("insufficient evidence")
    for citation in note.citations:
        links = " ".join(_link(evidence[i]) for i in citation.evidence_ids if i in evidence)
        parts.append(f"{citation.claim} {links}".strip())
    if note.removed_claims:
        removed = "\n".join(f"- {r.claim} — {r.reason}" for r in note.removed_claims)
        parts.append(f"## Removed claims\n\n{removed}")
    if note.suggested_edits:
        edits = "\n".join(f"- {e}" for e in note.suggested_edits)
        parts.append(f"## Suggested edits\n\n{edits}")
    return "\n\n".join(parts) + "\n"


def _link(evidence: Evidence) -> str:
    """`[[note#Heading]]`, or `[[note]]` without a heading; community evidence stays plain text."""
    if evidence.locator.startswith("community:"):
        return evidence.locator
    path, _, heading = evidence.locator.partition("#")
    target = path.removesuffix(".md")
    if heading:
        target += "#" + heading.replace(" > ", "#")
    return f"[[{target}]]"
