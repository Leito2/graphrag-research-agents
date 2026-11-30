"""Render a real run transcript to an SVG terminal picture for the README (GRA-006 T7, ADR-037).

Usage: python scripts/render_terminal.py --from run.txt --to docs/images/run.svg [--title T] [--width 110]

The text is printed as is: rich markup and highlighting are off, so `[[wikilinks]]` stay visible.
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

from rich.console import Console


def render(text: str, title: str, width: int = 110) -> str:
    console = Console(record=True, width=width, file=io.StringIO(), color_system="truecolor")
    console.print(text.rstrip("\n"), markup=False, highlight=False, emoji=False, soft_wrap=False)
    return console.export_svg(title=title)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="render_terminal", description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source", type=Path, required=True)
    parser.add_argument("--to", dest="target", type=Path, required=True)
    parser.add_argument("--title", default="terminal")
    parser.add_argument("--width", type=int, default=110)
    args = parser.parse_args(argv)
    svg = render(args.source.read_text(encoding="utf-8"), args.title, args.width)
    args.target.write_text(svg, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
