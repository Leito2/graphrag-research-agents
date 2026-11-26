"""Aggregate summary of the retrieval modes for the README table (GRA-006 REQ-77).

A pure function from scored runs to a dict. Only whitelisted aggregate fields are copied, so no question,
answer or note text can reach the summary file, whatever a run holds.
"""

from researchcore.eval.metrics import compare

MODES = {"vector": "B0", "local": "B2", "global": "B3"}  # mode -> alias in the README table
_TYPE_FIELDS = ("questions", "abstained", "correctness", "citation_precision")


class MissingRun(ValueError):
    """A mode has no valid scored run to summarize."""

    def __init__(self, mode: str):
        super().__init__(f"no valid scored run for mode {mode!r}: run `make eval MODE={mode}` first")
        self.mode = mode


def summarize(runs: dict[str, dict], date: str) -> dict:
    """`runs` maps each mode to its latest valid run (the JSON of a `RunResult`)."""
    for mode in MODES:
        if mode not in runs:
            raise MissingRun(mode)
    b0 = runs["vector"]
    for mode in MODES:
        if runs[mode]["snapshot_id"] != b0["snapshot_id"]:
            raise ValueError(f"mode {mode!r} was scored on another snapshot than B0; run it again")
    modes = {}
    for mode, alias in MODES.items():
        run = runs[mode]
        entry = {
            "alias": alias,
            "questions": run["questions"],
            "abstention_f1": run["abstention_f1"],
            "recall_at_10": run["recall_at_10"],
            "per_type": {
                qtype: {k: values.get(k) for k in _TYPE_FIELDS} for qtype, values in run["per_type"].items()
            },
        }
        if mode != "vector":
            entry["vs_b0"] = compare(run["per_type"], b0["per_type"])
        modes[mode] = entry
    return {"date": date, "snapshot_id": b0["snapshot_id"], "questions": b0["questions"], "modes": modes}
