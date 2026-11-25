"""`python -m evaluation snapshot|hidden-links|index|generate|review`: the frozen test bed (GRA-002)."""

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
from researchcore.eval.questions import (
    apply_reviews,
    check_mix,
    generate_set,
    require_reviewed,
    review_sample,
)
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


def _generate(rt: EvalRuntime, args: argparse.Namespace) -> int:
    notes = _verified_notes(rt, args.snapshot)
    hidden = {(h.source, h.target) for h in rt.snapshotter.load_hidden_links(args.snapshot)}
    s = rt.settings
    questions = generate_set(
        notes,
        hidden,
        rt.vault_llm(),
        s.generator_alias,
        args.total,
        args.seed,
        answer_family=s.answer_family,
        is_covered=rt.coverage(),
    )
    check_mix(questions)  # REQ-28
    rt.sets.save(args.version, questions, args.snapshot, args.seed)
    print(f"set {args.version}: {len(questions)} questions from snapshot {args.snapshot}")
    return 0


def _review(rt: EvalRuntime, args: argparse.Namespace) -> int:
    questions = rt.sets.load(args.version)
    seed = rt.sets.meta(args.version)["seed"]
    sample = review_sample(questions, seed)
    path = rt.sets.review_path(args.version)
    if not path.exists():
        rt.sets.write_review_template(args.version, sample, questions)
        print(
            f"review {len(sample)} questions in {path}: set each verdict to ok, ambiguous, wrong or "
            "leaks-answer, then run this command again"
        )
        return 0
    verdicts = rt.sets.load_verdicts(args.version)
    require_reviewed(sample, verdicts)  # REQ-30
    kept, rates = apply_reviews(questions, verdicts)  # REQ-31
    meta = {
        **rt.sets.meta(args.version),
        "reviewed": len(sample),
        "kept": len(kept),
        "rejection_rates": rates,
    }
    rt.sets.write_meta(args.version, meta)
    print(f"set {args.version}: {len(kept)} of {len(questions)} questions kept; rejection rates {rates}")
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
    gen = commands.add_parser("generate", help="write a question set with known answers")
    gen.add_argument("--snapshot", required=True)
    gen.add_argument("--version", required=True)
    gen.add_argument("--total", type=int, default=300)
    gen.add_argument("--seed", type=int, default=13)
    review = commands.add_parser("review", help="draw the 10%% review sample, then apply your verdicts")
    review.add_argument("--version", required=True)
    args = parser.parse_args(argv)
    try:
        settings = EvalSettings.from_env(os.environ if env is None else env, repo_root or Path.cwd())
        runtime = build(settings)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        commands_by_name = {
            "snapshot": _snapshot,
            "hidden-links": _hidden_links,
            "index": _index,
            "generate": _generate,
            "review": _review,
        }
        return commands_by_name[args.command](runtime, args)
    finally:
        runtime.close()


if __name__ == "__main__":
    sys.exit(main())
