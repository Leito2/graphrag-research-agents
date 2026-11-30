"""`scripts/render_terminal.py` (GRA-006 T7, ADR-037): a transcript renders to an SVG that holds its text."""
import html
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("render_terminal", ROOT / "scripts" / "render_terminal.py")
render_terminal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_terminal)

TRANSCRIPT = "thread: 6064ee70\n[[03 Retrieval/BM25#BM25]] [link](https://x.test)\nwaiting for approval\n"


def _text(svg: str) -> str:
    """The visible text of a rich SVG: its <text> nodes, unescaped, non-breaking spaces as spaces."""
    return html.unescape("".join(re.findall(r"<text[^>]*>([^<]*)</text>", svg))).replace("\xa0", " ")


def test_a_transcript_renders_to_an_svg_that_holds_its_text_and_brackets_verbatim():
    svg = render_terminal.render(TRANSCRIPT, title="make demo")

    assert svg.startswith("<svg")
    text = _text(svg)
    assert "thread: 6064ee70" in text
    assert "[[03 Retrieval/BM25#BM25]]" in text      # rich markup is off: brackets are text
    assert "waiting for approval" in text
    assert "make demo" in text


def test_main_reads_from_and_writes_the_svg(tmp_path):
    source, target = tmp_path / "run.txt", tmp_path / "run.svg"
    source.write_text(TRANSCRIPT, encoding="utf-8")

    assert render_terminal.main(["--from", str(source), "--to", str(target), "--title", "demo"]) == 0
    assert "waiting for approval" in _text(target.read_text(encoding="utf-8"))
