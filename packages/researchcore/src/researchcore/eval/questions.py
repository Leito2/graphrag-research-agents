"""Question sets with known answers (REQ-28 – REQ-31, GRA-002 design §8).

A generator of a different model family than the answerer writes each question from notes picked here, so the
ground truth (type, sources, expected answer) is known by construction. A stratified 10% sample is reviewed by
hand before any metric is reported.
"""

from __future__ import annotations

import json
import math
import random
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from researchcore.ports import LLMOutputError
from researchcore.vault.parser import parse_note
from researchcore.vault.resolver import LinkResolver

if TYPE_CHECKING:
    from collections.abc import Callable

    from researchcore.llm import VaultAwareLLM

TARGET_MIX = {"one_hop": 0.30, "multi_hop": 0.30, "comparison": 0.15, "global": 0.10, "unanswerable": 0.15}
INSUFFICIENT = "insufficient evidence"
MAX_NOTE_CHARS = 3000
_FAMILIES = ("gemma", "gpt-oss", "qwen", "llama", "claude", "mistral", "mock")
_QA = {
    "type": "object",
    "required": ["question", "answer"],
    "properties": {"question": {"type": "string"}, "answer": {"type": "string"}},
}
_Q_ONLY = {"type": "object", "required": ["question"], "properties": {"question": {"type": "string"}}}
_SELF_CONTAINED = (
    "The question must be self-contained: a reader who never saw these notes must understand it. Name the "
    "topic, course or concepts explicitly; never write 'this note', 'the first note', 'this folder', "
    "'this course' or a note number."
)
# A question that points at the notes it was written from cannot be answered by someone who never saw them.
_LEANS_ON_CONTEXT = re.compile(
    r"\b(?:this|that|the|these|those|both)\s+(?:first\s+|second\s+|two\s+)?"
    r"(?:notes?|folders?|courses?|modules?|sections?)\b|\bnote\s+\d+"
    # the same in Spanish: the vault mixes both languages and the generator answers in the note's language
    r"|\b(?:est[aeo]s?|es[aeo]s?|aquel(?:la|los|las)?|la|las|el|los|ambas|ambos)\s+"
    r"(?:dos\s+|primer[ao]?\s+|segund[ao]\s+)?(?:notas?|carpetas?|cursos?|m[oó]dulos?|secci[oó]n(?:es)?)\b"
    r"|\bnota\s+\d+",
    re.IGNORECASE,
)

_ASK = {
    "one_hop": "Write one question that this note answers on its own, and its short correct answer.",
    "multi_hop": "Write one question that needs ALL of these linked notes to answer (not just one of them), "
    "and its correct answer.",
    "comparison": "Write one question that compares or contrasts what these two notes say, and its answer.",
    "global": "These are the notes of one folder (title and tags). Write one broad question about the "
    "folder's "
    "main themes, and a reference answer of 3-5 sentences.",
    "unanswerable": "These are the folders and some titles of a study vault. Write one technical question "
    "on a "
    "topic that this vault clearly does NOT cover.",
}


@dataclass(frozen=True)
class Question:
    id: str
    type: str
    question: str
    expected: str
    sources: tuple[str, ...]
    generator: str = ""
    seed: int = 0


class MixOutOfRange(ValueError):
    pass


class ReviewPending(RuntimeError):
    pass


def model_family(model: str) -> str:
    name = model.lower()
    return next((f for f in _FAMILIES if f in name), re.split(r"[-:/ ]", name)[0])


def _allocate(total: int, weights: dict[str, float]) -> dict[str, int]:
    """Largest-remainder split of `total` by `weights` (ties go to the first key)."""
    exact = {k: total * w for k, w in weights.items()}
    counts = {k: math.floor(v) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: -(exact[k] - counts[k]))[: total - sum(counts.values())]:
        counts[k] += 1
    return counts


def plan_counts(total: int) -> dict[str, int]:
    return _allocate(total, TARGET_MIX)


def check_mix(questions: list[Question], tolerance: float = 0.05) -> None:
    for qtype, target in TARGET_MIX.items():
        share = sum(q.type == qtype for q in questions) / max(1, len(questions))
        if abs(share - target) > tolerance:
            counts = ", ".join(f"{t} {sum(q.type == t for q in questions)}" for t in TARGET_MIX)
            raise MixOutOfRange(
                f"{qtype} is {share:.0%} of the set; the target is {target:.0%} ± 5 points "
                f"(counts: {counts} (of {len(questions)}))"
            )


# ---- generation ---------------------------------------------------------------------------------------


def _edges(notes: dict[str, str], hidden_pairs: set[tuple[str, str]]) -> dict[str, list[str]]:
    resolver = LinkResolver(sorted(notes))
    edges: dict[str, list[str]] = {}
    for source, text in notes.items():
        for link in parse_note(text, source).links:
            target = None if link.embed else resolver.resolve(link.target, source)
            if target and target != source and (source, target) not in hidden_pairs:
                edges.setdefault(source, [])
                if target not in edges[source]:
                    edges[source].append(target)
    return edges


def _pick(
    qtype: str,
    rng: random.Random,
    paths: list[str],
    edges: dict[str, list[str]],
    folders: dict[str, list[str]],
) -> tuple[str, ...] | None:
    if qtype == "one_hop":
        return (rng.choice(paths),)
    if qtype == "multi_hop":
        chain = [rng.choice(sorted(edges))] if edges else []
        for _ in range(rng.choice([1, 2])):
            options = [t for t in edges.get(chain[-1], []) if t not in chain] if chain else []
            if not options:
                break
            chain.append(rng.choice(options))
        return tuple(chain) if len(chain) >= 2 else None
    if qtype == "comparison":
        linked = [(s, t) for s in sorted(edges) for t in edges[s]]
        same = [(a, b) for group in folders.values() for a, b in zip(group, group[1:], strict=False)]
        pairs = linked + same
        return tuple(rng.choice(pairs)) if pairs else None
    if qtype == "global":
        return tuple(folders[rng.choice(sorted(folders))])
    return ()  # unanswerable


# Fields far from a study vault: each unanswerable attempt draws one, so a deterministic local model does not
# repeat one covered question on every retry.
_FAR_FIELDS = (
    "geology",
    "cooking",
    "maritime law",
    "ornithology",
    "medieval history",
    "knitting",
    "football tactics",
    "plumbing",
    "opera",
    "beekeeping",
    "astronomy",
    "tax accounting",
    "dentistry",
    "viticulture",
    "sailing",
)


def _context(
    qtype: str,
    sources: tuple[str, ...],
    notes: dict[str, str],
    folders: dict[str, list[str]],
    rng: random.Random,
) -> str:
    if qtype == "global":
        return "\n".join(
            f"- {PurePosixPath(p).stem} {sorted(parse_note(notes[p], p).tags)}" for p in sources[:80]
        )
    if qtype == "unanswerable":
        titles = [PurePosixPath(p).stem for group in folders.values() for p in group]
        sample = rng.sample(titles, min(60, len(titles)))
        return (
            "Folders: "
            + ", ".join(sorted(folders))
            + "\nSome titles: "
            + ", ".join(sample)
            + f"\nPick the topic from this field: {rng.choice(_FAR_FIELDS)}"
        )
    return "\n\n".join(f"## Note: {PurePosixPath(p).stem}\n{notes[p][:MAX_NOTE_CHARS]}" for p in sources)


def _parse(text: str) -> dict | None:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(cleaned)
    except ValueError:
        return None
    return data if isinstance(data, dict) and str(data.get("question", "")).strip() else None


def generate_set(
    notes: dict[str, str],
    hidden_pairs: set[tuple[str, str]],
    llm: VaultAwareLLM,
    alias: str,
    total: int,
    seed: int,
    answer_family: str,
    is_covered: Callable[[str], bool],
) -> list[Question]:
    """Questions in the planned mix. Multi-hop chains use only links that were not hidden (ADR-019)."""
    rng, paths = random.Random(seed), sorted(notes)
    edges = _edges(notes, hidden_pairs)
    folders: dict[str, list[str]] = {}
    for p in paths:
        folders.setdefault(p.split("/", 1)[0] if "/" in p else "(root)", []).append(p)
    questions: list[Question] = []
    for qtype, wanted in plan_counts(total).items():
        made = 0
        for _ in range(wanted * 3):
            if made == wanted:
                break
            if (sources := _pick(qtype, rng, paths, edges, folders)) is None:
                continue
            messages = [
                {
                    "role": "system",
                    "content": "You write evaluation questions for a personal study "
                    "vault. Reply with one JSON object only.",
                },
                {
                    "role": "user",
                    "content": f"{_ASK[qtype]} {_SELF_CONTAINED}\n\n"
                    f"{_context(qtype, sources, notes, folders, rng)}",
                },
            ]
            try:
                done = llm.complete(
                    alias,
                    messages,
                    carries_vault_text=True,
                    sources=sources,
                    max_tokens=1024,  # reasoning models (gpt-oss) spend tokens before the JSON; 400 cut it
                    json_schema=_Q_ONLY if qtype == "unanswerable" else _QA,
                )
            except LLMOutputError:
                continue
            if done.degraded or model_family(done.model) == answer_family:
                continue  # REQ-29: never the answerer's family
            if (data := _parse(done.text)) is None:
                continue
            question = str(data["question"]).strip()
            if _LEANS_ON_CONTEXT.search(question):
                continue
            if qtype == "unanswerable" and is_covered(question):
                continue
            expected = INSUFFICIENT if qtype == "unanswerable" else str(data.get("answer", "")).strip()
            made += 1
            questions.append(
                Question(
                    f"{qtype}-{made:03d}",
                    qtype,
                    question,
                    expected,
                    () if qtype == "unanswerable" else sources,
                    f"{alias}:{done.provider}:{done.model}",
                    seed,
                )
            )
    return questions


# ---- review ---------------------------------------------------------------------------------------------


def review_sample(questions: list[Question], seed: int, fraction: float = 0.1) -> list[str]:
    """A stratified sample: about `fraction` of the set, at least one question of every type present."""
    by_type: dict[str, list[str]] = {}
    for q in questions:
        by_type.setdefault(q.type, []).append(q.id)
    weights = {t: len(ids) / len(questions) for t, ids in by_type.items()}
    counts = _allocate(round(fraction * len(questions)), weights)
    rng = random.Random(seed)
    return sorted(i for t, ids in by_type.items() for i in rng.sample(sorted(ids), max(1, counts[t])))


def require_reviewed(sample: list[str], verdicts: dict[str, str]) -> None:
    missing = [i for i in sample if not verdicts.get(i)]
    if missing:
        raise ReviewPending(f"{len(missing)} of {len(sample)} sampled questions have no review yet")


def apply_reviews(
    questions: list[Question], verdicts: dict[str, str]
) -> tuple[list[Question], dict[str, float]]:
    """Drop every question reviewed as not ok, and report the rejection rate per type in the sample."""
    kept = [q for q in questions if verdicts.get(q.id, "ok") == "ok"]
    rates = {}
    for qtype in TARGET_MIX:
        sampled = [q for q in questions if q.type == qtype and q.id in verdicts]
        rates[qtype] = sum(verdicts[q.id] != "ok" for q in sampled) / len(sampled) if sampled else 0.0
    return kept, rates
