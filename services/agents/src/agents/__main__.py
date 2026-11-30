"""`python -m agents ask | research | resume | pending`: a human approves the note (REQ-53, REQ-67)."""

import argparse
import os
import sys
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path

from agents.graph import Outcome
from agents.settings import MODES, AgentSettings
from agents.wiring import AgentRuntime, build_agent
from researchadapters.dotenv import environment
from researchadapters.gateway_llm import GatewayRequestError, GatewayUnavailable

Prompt = Callable[[str], str]


def _decide(rt: AgentRuntime, outcome: Outcome, args: argparse.Namespace, prompt: Prompt) -> int:
    """Show a note waiting for approval, then approve or reject it. Flags skip the prompt (scripts, tests)."""
    if outcome.status != "awaiting_approval":
        print(f"thread {outcome.thread_id} is already {outcome.status}")
        return 0
    print(outcome.note)
    print(f"path: {outcome.planned_path}")
    if outcome.degraded_steps:
        print(f"degraded steps: {', '.join(outcome.degraded_steps)}")
    if outcome.degraded_providers:
        print(f"degraded providers: {', '.join(outcome.degraded_providers)}")
    approve = getattr(args, "approve", None)
    if approve is None:
        if getattr(args, "no_prompt", False):
            print(f"waiting for approval; decide with: {args.resume_command} {outcome.thread_id}")
            return 0
        approve = prompt("approve? [y/N] ").strip().lower() in ("y", "yes")
    outcome = rt.agent.resume(outcome.thread_id, approve)
    print(f"written: {outcome.written_path}" if approve else "rejected: nothing written")
    return 0


def _investigate(rt: AgentRuntime, settings: AgentSettings, args: argparse.Namespace, prompt: Prompt) -> int:
    print(f"thread: {args.thread_id}", flush=True)
    mode = args.mode or settings.retrieval
    rt.use_mode(mode)
    outcome = rt.agent.start(
        args.question,
        mode="deep-research" if args.command == "research" else "ask",
        retrieval_mode=mode,
        max_iterations=settings.max_iterations,
        thread_id=args.thread_id,
    )
    return _decide(rt, outcome, args, prompt)


def _resume(rt: AgentRuntime, settings: AgentSettings, args: argparse.Namespace, prompt: Prompt) -> int:
    try:
        outcome = rt.agent.awaiting(args.thread_id)
        rt.use_mode(rt.agent.retrieval_mode(args.thread_id))
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"thread: {args.thread_id}", flush=True)
    return _decide(rt, outcome or rt.agent.resume(args.thread_id), args, prompt)


def _pending(rt: AgentRuntime, settings: AgentSettings, args: argparse.Namespace, prompt: Prompt) -> int:
    for thread_id, question in rt.agent.pending():
        print(f"{thread_id}\t{question}")
    return 0


def main(
    argv: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    build: Callable[[AgentSettings], AgentRuntime] = build_agent,
    prompt: Prompt = input,
    resume_command: str = "python -m agents resume",
) -> int:
    """`resume_command` is what the hints tell the user to run; a wrapper names its own."""
    parser = argparse.ArgumentParser(prog="agents", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text, positional in (
        ("ask", "investigate a question and propose a cited note", "question"),
        ("research", "research a topic in the vault and on the web", "topic"),
    ):
        investigate = commands.add_parser(name, help=help_text)
        investigate.add_argument("question", metavar=positional)
        investigate.add_argument("--mode", choices=MODES, help="retrieval mode (default: ASK_RETRIEVAL)")
        investigate.add_argument(
            "--no-prompt", action="store_true", help="stop at the approval; decide with `resume`"
        )
    resume = commands.add_parser("resume", help="continue a thread from its last checkpoint")
    resume.add_argument("thread_id")
    decision = resume.add_mutually_exclusive_group()
    decision.add_argument("--approve", action="store_const", const=True, help="approve without asking")
    decision.add_argument("--reject", dest="approve", action="store_const", const=False)
    commands.add_parser("pending", help="list the threads waiting for approval")
    args = parser.parse_args(argv)
    args.resume_command = resume_command
    for stream in (sys.stdout, sys.stderr):  # a redirected stdout on Windows is cp1252; notes hold any text
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        settings = AgentSettings.from_env(environment(Path(".env"), os.environ) if env is None else env)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.command in ("ask", "research", "resume") and not settings.gateway_key:
        print(f"error: {args.command} calls the LLM gateway: set LLM_GATEWAY_KEY", file=sys.stderr)
        return 2
    if args.command in ("ask", "research"):
        args.thread_id = uuid.uuid4().hex
    runtime = build(settings)
    try:
        handlers = {"ask": _investigate, "research": _investigate, "resume": _resume, "pending": _pending}
        return handlers[args.command](runtime, settings, args, prompt)
    except GatewayUnavailable as error:  # the last good checkpoint is kept (REQ-07, ADR-030)
        resume_cmd = f"{resume_command} {args.thread_id}"
        print(f"error: LLM gateway unavailable ({error}); resume with: {resume_cmd}", file=sys.stderr)
        return 3
    except GatewayRequestError as error:  # the gateway refused the request: fix the cause, then resume
        resume_cmd = f"{resume_command} {args.thread_id}"
        hint = (
            "check LLM_GATEWAY_KEY and the client's entry in the gateway's config/clients.yaml; "
            if error.status in (401, 403)  # only an auth refusal points at the key
            else ""
        )
        print(f"error: {error}; {hint}resume with: {resume_cmd}", file=sys.stderr)
        return 2
    finally:
        runtime.close()


if __name__ == "__main__":
    sys.exit(main())
