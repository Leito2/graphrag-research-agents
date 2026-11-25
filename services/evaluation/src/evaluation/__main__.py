"""`python -m evaluation snapshot | hidden-links | index`: build the frozen test bed (GRA-002)."""

import argparse
import datetime
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from evaluation.settings import EvalSettings
from evaluation.wiring import EvalRuntime, build_eval_runtime
from researchadapters.fs_vault import iter_vault, on_disk
from researchcore.eval.hidden_links import hide_links
from researchcore.eval.snapshot import eligible_notes, require_unchanged


def _snapshot(rt: EvalRuntime, args: argparse.Namespace) -> int:
    notes = eligible_notes(rt.vault, rt.settings.vault.policy())
    manifest = rt.snapshotter.create(notes, date=args.date or datetime.date.today().strftime("%Y%m%d"))
    print(f"snapshot {manifest.snapshot_id}: {len(manifest.notes)} notes")
    return 0


def _verified_notes(rt: EvalRuntime, snapshot_id: str) -> dict[str, str]:
    require_unchanged(rt.snapshotter.load_manifest(snapshot_id), rt.snapshotter.current(snapshot_id))
    root = rt.snapshotter.notes_dir(snapshot_id)
    return {p: on_disk(root / p).read_text(encoding="utf-8") for p in iter_vault(root, ())}


def _hidden_links(rt: EvalRuntime, args: argparse.Namespace) -> int:
    hidden = hide_links(_verified_notes(rt, args.snapshot), fraction=args.fraction, seed=args.seed)
    rt.snapshotter.write_hidden(args.snapshot, hidden)
    print(f"hidden {len(hidden.links)} links in snapshot {args.snapshot} (seed {args.seed})")
    return 0


def _index(rt: EvalRuntime, args: argparse.Namespace) -> int:
    _verified_notes(rt, args.snapshot)  # REQ-26: never index a changed snapshot
    report = rt.eval_indexer(rt.snapshotter.hidden_dir(args.snapshot)).full_index()
    print(f"indexed {report.indexed}, unchanged {report.unchanged}, removed {report.removed}")
    return 0


def main(
    argv: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    build: Callable[[EvalSettings], EvalRuntime] = build_eval_runtime,
    repo_root: Path | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="evaluation", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    snap = commands.add_parser(
        "snapshot", help="freeze the eligible notes outside the repository and the vault"
    )
    snap.add_argument("--date", help="YYYYMMDD; today by default")
    hidden = commands.add_parser("hidden-links", help="remove a seeded share of note-to-note links")
    hidden.add_argument("--snapshot", required=True)
    hidden.add_argument("--seed", type=int, default=13)
    hidden.add_argument("--fraction", type=float, default=0.1)
    index = commands.add_parser("index", help="index the hidden-link copy into neo4j-eval")
    index.add_argument("--snapshot", required=True)
    args = parser.parse_args(argv)
    try:
        settings = EvalSettings.from_env(os.environ if env is None else env, repo_root or Path.cwd())
        runtime = build(settings)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        return {"snapshot": _snapshot, "hidden-links": _hidden_links, "index": _index}[args.command](
            runtime, args
        )
    finally:
        runtime.close()


if __name__ == "__main__":
    sys.exit(main())
