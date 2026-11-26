import pytest

from researchcore.eval.summary import MissingRun, summarize


def run(mode: str, correctness: float, citation: float, **extra) -> dict:
    return {
        "run_id": f"v1-{mode}-20261125-100000",
        "snapshot_id": "20261120",
        "set_version": "v1",
        "mode": mode,
        "aliases": {"answer": "smart", "judge": "judge"},
        "questions": 30,
        "per_type": {
            "lookup": {
                "questions": 20,
                "abstained": 0.05,
                "correctness": correctness,
                "citation_precision": citation,
            },
            "unanswerable": {
                "questions": 10,
                "abstained": 0.9,
                "correctness": None,
                "citation_precision": None,
            },
        },
        "abstention_f1": 0.8,
        "recall_at_10": 0.25,
        "valid": True,
        **extra,
    }


def runs() -> dict[str, dict]:
    return {
        "vector": run("vector", 0.5, 0.6),
        "local": run("local", 0.6, 0.7),
        "global": run("global", 0.4, 0.5, recall_at_10=None),
    }


def test_req_77_summary_holds_aggregates_per_mode_with_the_difference_to_b0():
    out = summarize(runs(), date="2026-11-25")

    assert (out["date"], out["snapshot_id"], out["questions"]) == ("2026-11-25", "20261120", 30)
    assert [(m, v["alias"]) for m, v in out["modes"].items()] == [
        ("vector", "B0"),
        ("local", "B2"),
        ("global", "B3"),
    ]
    local = out["modes"]["local"]
    assert local["per_type"]["lookup"]["correctness"] == 0.6
    assert local["abstention_f1"] == 0.8 and local["recall_at_10"] == 0.25
    assert local["vs_b0"]["lookup"] == {"correctness": 10.0, "citation_precision": 10.0, "abstained": 0.0}
    assert out["modes"]["global"]["vs_b0"]["lookup"]["correctness"] == -10.0
    assert "vs_b0" not in out["modes"]["vector"]


def test_req_77_summary_names_the_mode_with_no_run():
    partial = runs()
    del partial["global"]
    with pytest.raises(MissingRun, match="global"):
        summarize(partial, date="2026-11-25")


def test_req_77_summary_refuses_modes_scored_on_different_snapshots():
    mixed = runs()
    mixed["local"]["snapshot_id"] = "20261001"
    with pytest.raises(ValueError, match="local.*snapshot"):
        summarize(mixed, date="2026-11-25")
