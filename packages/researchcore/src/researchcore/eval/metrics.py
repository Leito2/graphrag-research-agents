"""Metric definitions (GRA-002 design §10). Pure functions, so each number in a report can be recomputed."""

from statistics import mean


def citation_precision(cited_notes: tuple[str, ...], sources: tuple[str, ...]) -> float | None:
    """Share of cited notes that are among the question's source notes; None when nothing was cited."""
    return sum(note in sources for note in cited_notes) / len(cited_notes) if cited_notes else None


def abstention_f1(pairs: list[tuple[bool, bool]]) -> float:
    """pairs = (answered "insufficient evidence", the question is unanswerable)."""
    tp = sum(said and truth for said, truth in pairs)
    fp = sum(said and not truth for said, truth in pairs)
    fn = sum(truth and not said for said, truth in pairs)
    if tp == 0:
        return 0.0
    precision, recall = tp / (tp + fp), tp / (tp + fn)
    return 2 * precision * recall / (precision + recall)


def recall_at_k(ranked: list[tuple[list[str], str]], k: int) -> float | None:
    """Share of hidden links whose target note is among the first k notes retrieved for its query."""
    return mean(target in notes[:k] for notes, target in ranked) if ranked else None


def cohen_kappa(a: list[bool], b: list[bool]) -> float | None:
    """Agreement beyond chance between two raters; None when chance agreement is total (e.g. one pair)."""
    if not a:
        return None
    observed = mean(x == y for x, y in zip(a, b, strict=True))
    pa, pb = mean(a), mean(b)
    chance = pa * pb + (1 - pa) * (1 - pb)
    return None if chance == 1 else (observed - chance) / (1 - chance)


def compare(per_type: dict[str, dict], baseline: dict[str, dict]) -> dict[str, dict[str, float | None]]:
    """Difference to the baseline in percentage points, per question type (REQ-47); None if either is None."""
    diff = {}
    for qtype, values in per_type.items():
        if qtype not in baseline:
            continue
        diff[qtype] = {}
        for metric in ("correctness", "citation_precision", "abstained"):
            ours, theirs = values.get(metric), baseline[qtype].get(metric)
            diff[qtype][metric] = None if ours is None or theirs is None else round((ours - theirs) * 100, 1)
    return diff
