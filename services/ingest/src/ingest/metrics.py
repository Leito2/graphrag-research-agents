"""Freshness log (REQ-20): one JSON line per committed change, in the inherited metrics.jsonl format.

It records paths and times only, never note content, so it is safe to keep next to the other run metrics.
"""
import json
from collections.abc import Iterable
from pathlib import Path

from researchcore.indexing import Freshness

METRIC = "index_freshness_seconds"


def append_freshness(path: Path, records: Iterable[Freshness]) -> None:
    rows = [json.dumps({"metric": METRIC, "path": r.path, "mtime": r.mtime, "committed_at": r.committed_at,
                        "seconds": r.seconds}) for r in records]
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")


def read_freshness_seconds(path: Path) -> list[float]:
    if not path.exists():
        return []
    rows = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    return [row["seconds"] for row in rows if row.get("metric") == METRIC]
