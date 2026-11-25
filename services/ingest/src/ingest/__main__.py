"""`python -m ingest full | watch | report | communities`: index the vault, keep it fresh, list problems, and
refresh the communities of the live index (REQ-56)."""
import argparse
import dataclasses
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
from researchadapters.dotenv import environment
from researchcore.communities import refresh_summaries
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

    watcher = VaultWatcher(rt.settings.vault_path, rt.indexer, observer=rt.settings.observer, on_report=log)
    stop = threading.Event()
    print(f"watching {rt.settings.vault_path} ({rt.settings.observer} observer); Ctrl+C to stop", flush=True)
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
    if args.json and Path(args.json).resolve().is_relative_to(rt.settings.vault_path.resolve()):
        print(f"error: refusing to write {args.json}: inside the vault, which is read-only", file=sys.stderr)
        return 2
    report = rt.indexer.report(read_freshness_seconds(rt.settings.metrics_path) or None)
    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(dataclasses.asdict(report), indent=2), encoding="utf-8")
    print(_format_report(report))
    return 0


def _communities(rt: Runtime, args: argparse.Namespace) -> int:
    store, query, embedder = rt.community_tools()
    store.compute()
    report = refresh_summaries(store, query, rt.vault_llm(), embedder, alias=rt.settings.summary_alias)
    print(
        f"communities: {len(store.communities())}; summarized {report.summarized}, reused {report.reused}, "
        f"failed {report.failed}"
    )
    return 0 if report.failed == 0 else 1


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None,
         build: Callable[[Settings], Runtime] = build_runtime) -> int:
    parser = argparse.ArgumentParser(prog="ingest", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("full", help="index every eligible note once")
    commands.add_parser("watch", help="catch up, then keep the index fresh while you edit")
    report = commands.add_parser("report", help="list unresolved links, orphans and problems")
    report.add_argument("--json", metavar="PATH", help="also write the report as JSON (outside the vault)")
    commands.add_parser("communities", help="compute communities and refresh their summaries (REQ-56)")
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env(environment(Path(".env"), os.environ) if env is None else env)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.command == "communities" and not settings.gateway_key:
        print("error: communities calls the LLM gateway: set LLM_GATEWAY_KEY", file=sys.stderr)
        return 2
    runtime = build(settings)
    try:
        commands_by_name = {"full": _full, "watch": _watch, "report": _report, "communities": _communities}
        return commands_by_name[args.command](runtime, args)
    finally:
        runtime.close()


if __name__ == "__main__":
    sys.exit(main())
