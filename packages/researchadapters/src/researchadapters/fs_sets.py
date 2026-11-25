"""Question sets on disk: questions and reviews under EVAL_HOME; only counts and rates in the repository
(REQ-27)."""

import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from researchcore.eval.questions import Question

VERDICTS = ("ok", "ambiguous", "wrong", "leaks-answer")


class FsSets:
    def __init__(self, eval_home: Path, meta_dir: Path):
        self._home, self._meta_dir = eval_home, meta_dir

    def _dir(self, version: str) -> Path:
        return self._home / "sets" / version

    def _meta_path(self, version: str) -> Path:
        return self._meta_dir / f"{version}.meta.json"

    def save(self, version: str, questions: list[Question], snapshot_id: str, seed: int) -> None:
        folder = self._dir(version)
        folder.mkdir(parents=True, exist_ok=True)
        rows = [json.dumps({**asdict(q), "sources": list(q.sources)}) for q in questions]
        (folder / "questions.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")
        self.write_meta(
            version,
            {
                "version": version,
                "snapshot_id": snapshot_id,
                "seed": seed,
                "questions": len(questions),
                "per_type": dict(Counter(q.type for q in questions)),
                "generators": sorted({q.generator for q in questions}),
            },
        )

    def load(self, version: str) -> list[Question]:
        lines = (self._dir(version) / "questions.jsonl").read_text(encoding="utf-8").splitlines()
        return [
            Question(**{**row, "sources": tuple(row["sources"])})
            for row in map(json.loads, filter(None, lines))
        ]

    def meta(self, version: str) -> dict:
        return json.loads(self._meta_path(version).read_text(encoding="utf-8"))

    def write_meta(self, version: str, meta: dict) -> None:
        self._meta_dir.mkdir(parents=True, exist_ok=True)
        self._meta_path(version).write_text(json.dumps(meta, indent=1), encoding="utf-8")

    def review_path(self, version: str) -> Path:
        return self._dir(version) / "review.jsonl"

    def write_review_template(self, version: str, sample: list[str], questions: list[Question]) -> Path:
        by_id = {q.id: q for q in questions}
        rows = [
            json.dumps(
                {
                    "id": i,
                    "type": by_id[i].type,
                    "question": by_id[i].question,
                    "expected": by_id[i].expected,
                    "sources": list(by_id[i].sources),
                    "verdict": "",
                    "note": "",
                },
                ensure_ascii=False,
            )
            for i in sample
        ]
        path = self.review_path(version)
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return path

    def load_verdicts(self, version: str) -> dict[str, str]:
        """id -> verdict for every sampled question ("" while not reviewed). Unknown verdicts are refused."""
        verdicts = {}
        for row in map(
            json.loads, filter(None, self.review_path(version).read_text(encoding="utf-8").splitlines())
        ):
            verdict = row.get("verdict", "").strip()
            if verdict and verdict not in VERDICTS:
                raise ValueError(f"review of {row['id']}: verdict must be one of {', '.join(VERDICTS)}")
            verdicts[row["id"]] = verdict
        return verdicts
