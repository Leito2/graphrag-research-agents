"""Evaluation results: aggregates in the repository, per-question answers under EVAL_HOME (REQ-27, REQ-35).

MLflow is optional (ADR-INH-009): when MLFLOW_TRACKING_URI is set and mlflow is installed, the run's metrics
are logged after dropping every key that could carry text (`content_`, `text_`, `doc_`).
"""

import json
import os
from dataclasses import asdict
from pathlib import Path

from researchcore.eval.run import RunResult

_TEXT_KEYS = ("content_", "text_", "doc_")


def flat_metrics(result: RunResult) -> dict[str, float]:
    metrics = {"abstention_f1": result.abstention_f1, "valid": float(result.valid)}
    if result.recall_at_10 is not None:
        metrics["recall_at_10"] = result.recall_at_10
    for qtype, values in result.per_type.items():
        metrics.update({f"{qtype}.{k}": float(v) for k, v in values.items() if v is not None})
    return {k: v for k, v in metrics.items() if not k.startswith(_TEXT_KEYS)}


class FsResults:
    def __init__(self, eval_home: Path, results_dir: Path):
        self._home, self._results = eval_home, results_dir

    def write(self, result: RunResult, rows: list[dict]) -> Path:
        self._results.mkdir(parents=True, exist_ok=True)
        path = self._results / f"{result.run_id}.json"
        path.write_text(json.dumps(asdict(result), indent=1), encoding="utf-8")
        answers = self._home / "runs" / result.run_id / "answers.jsonl"
        answers.parent.mkdir(parents=True, exist_ok=True)
        answers.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8"
        )
        self._log_mlflow(result)
        return path

    def latest_baseline(self, snapshot_id: str, set_version: str, answer_alias: str) -> dict | None:
        """The newest valid `vector` (B0) result on the same snapshot, set and answering alias."""
        candidates = []
        for path in self._results.glob("*.json") if self._results.exists() else []:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (
                data.get("mode") == "vector"
                and data.get("valid")
                and data.get("snapshot_id") == snapshot_id
                and data.get("set_version") == set_version
                and data.get("aliases", {}).get("answer") == answer_alias
            ):
                candidates.append((path.stat().st_mtime, data))
        return max(candidates, key=lambda item: item[0])[1] if candidates else None

    def latest_scored(self, mode: str) -> dict | None:
        """The newest valid result of `mode` (an invalid run's scores are not results)."""
        candidates = []
        for path in self._results.glob("*.json") if self._results.exists() else []:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("mode") == mode and data.get("valid"):
                candidates.append((path.stat().st_mtime, data))
        return max(candidates, key=lambda item: item[0])[1] if candidates else None

    @staticmethod
    def _log_mlflow(result: RunResult) -> None:
        if not os.environ.get("MLFLOW_TRACKING_URI"):
            return
        try:
            import mlflow
        except ImportError:
            return
        with mlflow.start_run(run_name=result.run_id):
            mlflow.log_params(
                {
                    "mode": result.mode,
                    "snapshot_id": result.snapshot_id,
                    "set_version": result.set_version,
                    **result.aliases,
                }
            )
            mlflow.log_metrics(flat_metrics(result))
