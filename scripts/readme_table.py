"""Write the evaluation table of the README from `docs/results/eval-summary.json` (GRA-006 REQ-77).

Usage: python scripts/readme_table.py [--summary PATH] [--readme PATH]     (also: make readme-table)

The table goes between `<!-- eval:start -->` and `<!-- eval:end -->` in the README; nothing else is touched,
and running it twice changes nothing. The summary holds aggregate scores only
(`python -m evaluation summary`), so no question or note text can reach the README.

Number format (fixed): rates are percentages with ONE decimal (`55.0%`); a difference to B0 is in percentage
points with a sign and one decimal (`+5.0 pp`, `-5.0 pp`, `0.0 pp`); abstention F1 has TWO decimals (`0.75`);
a metric that does not apply is `n/a`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

START, END = "<!-- eval:start -->", "<!-- eval:end -->"
ROOT = Path(__file__).resolve().parents[1]


def _rate(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _points(value: float | None) -> str:
    if value is None:
        return ""
    rounded = round(value, 1)
    return f" ({rounded:+.1f} pp)" if rounded else " (0.0 pp)"


def _cell(value: str) -> str:
    return value.replace("|", r"\|")


def render(summary: dict) -> str:
    """The Markdown for the README: one line of context and two tables. Pure."""
    modes = summary["modes"]
    names = ", ".join(f"{m['alias']} = {mode}" for mode, m in modes.items())
    lines = [
        f"Snapshot {summary['snapshot_id']}, {summary['questions']} questions, scored on {summary['date']}. "
        "Rates are percentages with one decimal; the figure in brackets is the difference to B0 in "
        "percentage points. `n/a` means the metric does not apply. "
        f"Modes: {names}.",
        "",
        "| Question type | Mode | Questions | Correctness | Citation precision | Abstained |",
        "|---|---|---|---|---|---|",
    ]
    baseline = next(iter(modes.values()))
    for qtype in baseline["per_type"]:
        for entry in modes.values():
            values = entry["per_type"].get(qtype)
            if values is None:
                continue
            delta = entry.get("vs_b0", {}).get(qtype, {})
            cells = [
                _cell(qtype),
                entry["alias"],
                str(values["questions"]),
                *(
                    _rate(values[m]) + _points(delta.get(m))
                    for m in ("correctness", "citation_precision", "abstained")
                ),
            ]
            lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "| Mode | Abstention F1 | Hidden-link Recall@10 |", "|---|---|---|"]
    for entry in modes.values():
        lines.append(f"| {entry['alias']} | {entry['abstention_f1']:.2f} | {_rate(entry['recall_at_10'])} |")
    return "\n".join(lines) + "\n"


def replace_block(readme: str, table: str) -> str:
    """The README with `table` between the markers. Raises ValueError if a marker is missing."""
    start, end = readme.find(START), readme.find(END)
    if start < 0 or end < start:
        raise ValueError(f"the README needs {START} followed by {END}")
    return readme[: start + len(START)] + "\n" + table + readme[end:]


def main(argv: list[str] | None = None) -> int:
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, default=ROOT / "docs" / "results" / "eval-summary.json")
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    args = parser.parse_args(argv)
    if not args.summary.is_file():
        print(f"error: {args.summary} not found: run `make eval-summary` first", file=sys.stderr)
        return 2
    try:
        table = render(json.loads(args.summary.read_text(encoding="utf-8")))
        updated = replace_block(args.readme.read_text(encoding="utf-8"), table)
    except (ValueError, KeyError) as error:
        print(f"error: {error!s}", file=sys.stderr)
        return 2
    with args.readme.open("w", encoding="utf-8", newline="\n") as out:
        out.write(updated)
    print(f"evaluation table written to {args.readme}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
