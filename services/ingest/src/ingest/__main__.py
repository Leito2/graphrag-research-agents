"""`python -m ingest full | watch | report`: index the vault, keep it fresh, and list what needs attention."""
import argparse
import json
import os
import sys
import threading
from collections.abc import Callable, Mapping
from pathlib import Path

from ingest.metrics import append_freshness, read_freshness_seconds
from ingest.settings import Settings
from ingest.watcher import VaultWatcher
from ingest.wiring import Runtime, build_runtime
from researchcore.indexing import IndexReport, VaultEvent, VaultReport


def _summary(report: IndexReport) -> str:
    lines = [f"indexed {report.indexed}, unchanged {report.unchanged}, removed {report.removed}, "
             f"relinked {report.relinked}"]
    if report.frontmatter_errors:
        lines.append(f"frontmatter errors: {len(report.frontmatter_errors)}")
    if report.unreadable:
        lines.append(f"unreadable files: {len(report.unreadable)}")
    return "\n".join(lines)


def _full(rt: Runtime, args: argparse.Namespace) -> int:
    print(_summary(rt.indexer.full_index()))
    return 0


def _watch(rt: Runtime, args: argparse.Namespace) -> int:
    metrics = rt.settings.metrics_path
    print(_summary(rt.indexer.reconcile()))

    def log(event: VaultEvent, report: IndexReport) -> None:
        append_freshness(metrics, report.freshness)
        seconds = ", ".join(f"{f.seconds:.2f}s" for f in report.freshness) or "no change"
        print(f"{event.kind} {event.path}: {seconds}", flush=True)

    watcher = VaultWatcher(rt.vault_root, rt.indexer, observer=rt.settings.observer, on_report=log)
    stop = threading.Event()
    print(f"watching {rt.vault_root} ({rt.settings.observer} observer); Ctrl+C to stop", flush=True)
    try:
        watcher.run(stop)
    except KeyboardInterrupt:
        stop.set()
    return 0


def _format_report(report: VaultReport) -> str:
    def plural(n: int) -> str:
        return f"{n} link" + ("" if n == 1 else "s")

    lines = [f"notes indexed: {report.notes}"]
    gaps = [f"unresolved link: {g.target} ({plural(g.count)})" for g in report.gaps]
    lines += gaps or ["no unresolved links"]
    lines += [f"orphan note: {path}" for path in report.orphans]
    lines += [f"frontmatter error: {path}" for path in report.frontmatter_errors]
    lines += [f"unreadable file: {path}" for path in report.unreadable]
    if report.freshness_p50 is not None:
        lines.append(f"freshness p50 {report.freshness_p50:.2f}s, p95 {report.freshness_p95:.2f}s")
    return "\n".join(lines)


def _report(rt: Runtime, args: argparse.Namespace) -> int:
    if args.json and Path(args.json).resolve().is_relative_to(rt.vault_root.resolve()):
        print(f"error: refusing to write {args.json}: inside the vault, which is read-only", file=sys.stderr)
        return 2
    report = rt.indexer.report(read_freshness_seconds(rt.settings.metrics_path) or None)
    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        gaps = [{"target": g.target, "count": g.count} for g in report.gaps]
        payload = {"notes": report.notes, "gaps": gaps,
                   "orphans": report.orphans, "frontmatter_errors": report.frontmatter_errors,
                   "unreadable": report.unreadable, "freshness_p50": report.freshness_p50,
                   "freshness_p95": report.freshness_p95}
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(_format_report(report))
    return 0


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None,
         build: Callable[[Settings], Runtime] = build_runtime) -> int:
    parser = argparse.ArgumentParser(prog="ingest", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("full", help="index every eligible note once")
    commands.add_parser("watch", help="catch up, then keep the index fresh while you edit")
    report = commands.add_parser("report", help="list unresolved links, orphans and problems")
    report.add_argument("--json", metavar="PATH", help="also write the report as JSON (outside the vault)")
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env(os.environ if env is None else env)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    runtime = build(settings)
    try:
        return {"full": _full, "watch": _watch, "report": _report}[args.command](runtime, args)
    finally:
        runtime.close()


if __name__ == "__main__":
    sys.exit(main())
