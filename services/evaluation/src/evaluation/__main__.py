"""`python -m evaluation snapshot|hidden-links|index|generate|review|communities|run|summary` (GRA-002)."""

import argparse
import datetime
import json
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from evaluation.settings import EvalSettings
from evaluation.wiring import EvalRuntime, build_eval_runtime
from researchadapters.dotenv import environment
from researchadapters.fs_vault import iter_vault, on_disk
from researchcore.answering import Answerer
from researchcore.communities import refresh_summaries
from researchcore.eval.hidden_links import hide_links
from researchcore.eval.metrics import compare
from researchcore.eval.questions import (
    apply_reviews,
    check_mix,
    generate_set,
    require_reviewed,
    review_sample,
)
from researchcore.eval.run import Judge, run_evaluation
from researchcore.eval.snapshot import eligible_notes, require_unchanged
from researchcore.eval.summary import MODES, summarize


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


def _communities(rt: EvalRuntime, args: argparse.Namespace) -> int:
    _verified_notes(rt, args.snapshot)  # the eval index must hold this snapshot
    store, query, embedder = rt.graph_tools()
    store.compute()
    report = refresh_summaries(store, query, rt.vault_llm(), embedder, alias=rt.settings.summary_alias)
    print(
        f"communities: {len(store.communities())}; summarized {report.summarized}, reused {report.reused}, "
        f"failed {report.failed}"
    )
    return 0 if report.failed == 0 else 1


def _run(rt: EvalRuntime, args: argparse.Namespace) -> int:
    s, snapshot = rt.settings, args.snapshot
    questions = rt.sets.load(args.version)
    run_id = args.run_id or f"{args.version}-{args.mode}-{datetime.datetime.now():%Y%m%d-%H%M%S}"
    result, rows = run_evaluation(
        run_id=run_id,
        manifest=rt.snapshotter.load_manifest(snapshot),
        current=rt.snapshotter.current(snapshot),
        set_version=args.version,
        questions=questions,
        sample=review_sample(questions, rt.sets.meta(args.version)["seed"]),
        verdicts=rt.sets.load_verdicts(args.version),
        retriever=rt.retriever(args.mode),
        answerer=Answerer(rt.vault_llm(), s.answer_alias),
        judge=Judge(rt.vault_llm(), s.judge_alias),
        hidden_links=rt.snapshotter.load_hidden_links(snapshot),
        notes=_verified_notes(rt, snapshot),
    )
    if args.mode != "vector":
        baseline = rt.results.latest_baseline(result.snapshot_id, args.version, s.answer_alias)
        if baseline:
            result.baseline, result.vs_baseline = (
                baseline["run_id"],
                compare(result.per_type, baseline["per_type"]),
            )
    path = rt.results.write(result, rows)
    status = "valid" if result.valid else f"INVALID ({result.invalid_reason})"
    print(f"run {run_id}: {result.questions} questions, {status}; results in {path}")
    for qtype, values in result.per_type.items():
        print(f"  {qtype}: {values}")
    print(f"  abstention F1 {result.abstention_f1:.2f}; Recall@10 {result.recall_at_10}")
    if args.mode != "vector":
        print(f"  vs B0 ({result.baseline or 'no valid B0 run yet'}): {result.vs_baseline}")
    return 0 if result.valid else 1


def _summary(rt: EvalRuntime, args: argparse.Namespace) -> int:
    runs = {mode: rt.results.latest_scored(mode) for mode in MODES}
    try:
        summary = summarize({m: r for m, r in runs.items() if r}, datetime.date.today().isoformat())
    except ValueError as error:  # MissingRun is one: nothing is written
        print(f"error: {error}", file=sys.stderr)
        return 2
    path = rt.settings.repo_root / args.out
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(f"summary of {', '.join(MODES)} written to {path}")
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
    comm = commands.add_parser("communities", help="compute communities and refresh their summaries")
    comm.add_argument("--snapshot", required=True)
    run = commands.add_parser("run", help="answer, judge and score one retrieval mode")
    run.add_argument("--snapshot", required=True)
    run.add_argument("--version", required=True)
    run.add_argument("--mode", default="vector")
    run.add_argument("--run-id")
    summ = commands.add_parser("summary", help="write the aggregate scores of B0, B2 and B3 for the README")
    summ.add_argument("--out", default="docs/results/eval-summary.json")
    args = parser.parse_args(argv)
    try:
        settings = EvalSettings.from_env(
            environment(Path(".env"), os.environ) if env is None else env, repo_root or Path.cwd()
        )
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
            "run": _run,
            "communities": _communities,
            "summary": _summary,
        }
        return commands_by_name[args.command](runtime, args)
    finally:
        runtime.close()


if __name__ == "__main__":
    sys.exit(main())
