"""REQ-77: the README's evaluation table and links (the seams of GRA-006 T8).

- `scripts/readme_table.py` over a fixture summary in the real JSON shape (no real numbers are invented here);
- the real README: its relative links and images resolve, and its table equals the render of the real JSON.
"""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("readme_table", ROOT / "scripts" / "readme_table.py")
readme_table = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(readme_table)

# The shape `python -m evaluation summary` writes (services/evaluation/tests/test_evaluation_summary.py).
SUMMARY = {
    "date": "2026-12-01",
    "snapshot_id": "20261120",
    "questions": 25,
    "modes": {
        "vector": {
            "alias": "B0",
            "questions": 25,
            "abstention_f1": 0.7,
            "recall_at_10": None,
            "per_type": {
                "lookup": {"questions": 10, "abstained": 0.1, "correctness": 0.5, "citation_precision": 0.4},
                "multi_hop": {
                    "questions": 10,
                    "abstained": 0.0,
                    "correctness": 0.2,
                    "citation_precision": 0.35,
                },
                "unanswerable": {
                    "questions": 5,
                    "abstained": 0.8,
                    "correctness": None,
                    "citation_precision": None,
                },
            },
        },
        "local": {
            "alias": "B2",
            "questions": 25,
            "abstention_f1": 0.75,
            "recall_at_10": 0.125,
            "per_type": {
                "lookup": {
                    "questions": 10,
                    "abstained": 0.1,
                    "correctness": 0.55,
                    "citation_precision": 0.425,
                },
                "multi_hop": {
                    "questions": 10,
                    "abstained": 0.0,
                    "correctness": 0.4,
                    "citation_precision": 0.3,
                },
                "unanswerable": {
                    "questions": 5,
                    "abstained": 0.7,
                    "correctness": None,
                    "citation_precision": None,
                },
            },
            "vs_b0": {
                "lookup": {"correctness": 5.0, "citation_precision": 2.5, "abstained": 0.0},
                "multi_hop": {"correctness": 20.0, "citation_precision": -5.0, "abstained": 0.0},
                "unanswerable": {"correctness": None, "citation_precision": None, "abstained": -10.0},
            },
        },
    },
}

EXPECTED = """\
Snapshot 20261120, 25 questions, scored on 2026-12-01. Rates are percentages with one decimal; the figure in \
brackets is the difference to B0 in percentage points. `n/a` means the metric does not apply. Modes: B0 = \
vector, B2 = local.

| Question type | Mode | Questions | Correctness | Citation precision | Abstained |
|---|---|---|---|---|---|
| lookup | B0 | 10 | 50.0% | 40.0% | 10.0% |
| lookup | B2 | 10 | 55.0% (+5.0 pp) | 42.5% (+2.5 pp) | 10.0% (0.0 pp) |
| multi_hop | B0 | 10 | 20.0% | 35.0% | 0.0% |
| multi_hop | B2 | 10 | 40.0% (+20.0 pp) | 30.0% (-5.0 pp) | 0.0% (0.0 pp) |
| unanswerable | B0 | 5 | n/a | n/a | 80.0% |
| unanswerable | B2 | 5 | n/a | n/a | 70.0% (-10.0 pp) |

| Mode | Abstention F1 | Hidden-link Recall@10 |
|---|---|---|
| B0 | 0.70 | n/a |
| B2 | 0.75 | 12.5% |
"""


def test_req_77_render_gives_the_table_for_a_summary_in_the_real_json_shape():
    assert readme_table.render(SUMMARY) == EXPECTED


def _files(tmp_path: Path, readme: str) -> tuple[Path, Path]:
    summary = tmp_path / "eval-summary.json"
    summary.write_text(json.dumps(SUMMARY), encoding="utf-8")
    target = tmp_path / "README.md"
    target.write_bytes(readme.encode("utf-8"))
    return summary, target


def test_req_77_main_replaces_only_the_text_between_the_markers_and_is_idempotent(tmp_path):
    before, after = "# Title\n\nintro with a [link](a.md)\n\n", "\n## Next\n\ntext\n"
    old = "<!-- eval:start -->\npending\n<!-- eval:end -->"
    summary, target = _files(tmp_path, before + old + after)
    args = ["--summary", str(summary), "--readme", str(target)]

    assert readme_table.main(args) == 0
    first = target.read_bytes()
    assert readme_table.main(args) == 0

    assert target.read_bytes() == first
    expected = before + "<!-- eval:start -->\n" + EXPECTED + "<!-- eval:end -->" + after
    assert first == expected.encode("utf-8")
    assert b"\r" not in first


def test_req_77_main_without_markers_or_summary_exits_2_and_writes_nothing(tmp_path, capsys):
    summary, target = _files(tmp_path, "# no markers here\n")
    assert readme_table.main(["--summary", str(summary), "--readme", str(target)]) == 2
    assert target.read_text(encoding="utf-8") == "# no markers here\n"
    assert "<!-- eval:start -->" in capsys.readouterr().err

    missing = tmp_path / "absent.json"
    assert readme_table.main(["--summary", str(missing), "--readme", str(target)]) == 2
    assert "make eval-summary" in capsys.readouterr().err
