"""REQ-75, REQ-76: `scripts/demo.py main` with recording fakes (the seam of GRA-006 T5). No real service."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("demo_script", ROOT / "scripts" / "demo.py")
demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo)

MAIN_ENV = {"NEO4J_URI": "bolt://localhost:7687", "VAULT_PATH": "C:/my/real/vault", "LLM_GATEWAY_KEY": "k"}


class Run:
    """Fakes for the four side effects; `calls` keeps their order."""

    def __init__(self, fail_at: str | None = None, code: int = 5) -> None:
        self.calls: list[tuple] = []
        self.fail_at, self.code = fail_at, code

    def _step(self, name: str, *args) -> int:
        self.calls.append((name, *args))
        return self.code if name == self.fail_at else 0

    def wipe(self, env) -> None:
        self.calls.append(("wipe", env["NEO4J_URI"]))

    def ensure_schema(self, env) -> None:
        self.calls.append(("schema", env["CHECKPOINTER_DSN"]))

    def run_ingest(self, argv, env) -> int:
        return self._step("ingest", *argv)

    def run_agents(self, argv, env) -> tuple[int, str | None]:
        code = self._step("agents", *argv)
        return code, f"id-{argv[0]}"

    def main(self, argv=None, env=None, **overrides) -> int:
        return demo.main(
            argv or [],
            MAIN_ENV if env is None else env,
            run_ingest=self.run_ingest,
            run_agents=self.run_agents,
            wipe=self.wipe,
            ensure_schema=self.ensure_schema,
            **overrides,
        )


def test_req_75_runs_wipe_schema_ingest_ask_research_in_order_and_prints_the_resume_commands(capsys):
    run = Run()

    assert run.main() == 0

    assert [c[:2] for c in run.calls] == [
        ("wipe", "bolt://localhost:7688"),
        ("schema", "postgresql://research:research@localhost:5432/research?options=-csearch_path%3Ddemo"),
        ("ingest", "full"),
        ("ingest", "communities"),
        ("agents", "ask"),
        ("agents", "research"),
    ]
    assert all(c[-1] == "--no-prompt" for c in run.calls if c[0] == "agents")
    out = capsys.readouterr().out
    assert "python scripts/demo.py resume id-ask" in out
    assert "python scripts/demo.py resume id-research" in out


def _demo_file(tmp_path: Path, **overrides: str) -> Path:
    """A copy of the committed .env.demo with some values replaced."""
    values = dict(
        line.split("=", 1) for line in (ROOT / ".env.demo").read_text("utf-8").splitlines()
        if "=" in line and not line.startswith("#")
    )
    path = tmp_path / ".env.demo"
    path.write_text("\n".join(f"{k}={v}" for k, v in {**values, **overrides}.items()), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("demo_overrides", "env", "message"),
    [
        ({"NEO4J_URI": "bolt://localhost:7687"}, MAIN_ENV, "7687"),
        ({"NEO4J_URI": "bolt://localhost:7688"}, {**MAIN_ENV, "NEO4J_URI": "bolt://localhost:7688"}, "same"),
        ({"VAULT_PATH": "C:/my/real/vault"}, MAIN_ENV, "demo/vault"),
        ({"VAULT_PATH": "demo/vault/.."}, MAIN_ENV, "demo/vault"),
        ({"NEO4J_URI": ""}, MAIN_ENV, "NEO4J_URI"),
    ],
)
def test_req_76_a_guard_stops_with_2_before_any_wipe_schema_ingest_or_agents(
    tmp_path, capsys, demo_overrides, env, message
):
    run = Run()

    code = run.main(env=env, demo_env_file=_demo_file(tmp_path, **demo_overrides))

    assert code == 2
    assert run.calls == []
    assert message in capsys.readouterr().err


def test_req_76_a_resume_runs_the_same_guards(tmp_path):
    run = Run()

    code = run.main(["resume", "abc"], demo_env_file=_demo_file(tmp_path, NEO4J_URI="bolt://localhost:7687"))

    assert code == 2
    assert run.calls == []


@pytest.mark.parametrize(
    ("fail_at", "ran"),
    [
        ("ingest", ["wipe", "schema", "ingest"]),
        ("agents", ["wipe", "schema", "ingest", "ingest", "agents"]),
    ],
)
def test_req_75_a_failing_step_stops_the_demo_with_its_exit_code(capsys, fail_at, ran):
    run = Run(fail_at=fail_at, code=3)

    assert run.main() == 3

    assert [c[0] for c in run.calls] == ran
    assert "resume" not in capsys.readouterr().out


def test_req_75_a_missing_thread_id_is_an_error_not_a_resume_command(capsys):
    run = Run()
    run.run_agents = lambda argv, env: (0, None)

    assert run.main() == 1
    assert "thread id" in capsys.readouterr().err


def test_req_75_the_steps_get_an_absolute_demo_vault_and_the_demo_settings_over_the_main_ones():
    seen: list[dict] = []
    run = Run()
    run.run_ingest = lambda argv, env: seen.append(dict(env)) or 0

    run.main()

    assert Path(seen[0]["VAULT_PATH"]) == ROOT / "demo" / "vault"
    assert seen[0]["NEO4J_URI"] == "bolt://localhost:7688"
    assert seen[0]["VAULT_EXCLUDE"] == ".obsidian,_private"
    assert seen[0]["RESEARCH_OUTPUT_DIR"] == "99 - Research Agent"
    assert seen[0]["LLM_GATEWAY_KEY"] == "k"          # a secret that only the main settings hold


@pytest.mark.parametrize("flag", [[], ["--approve"], ["--reject"]])
def test_req_75_resume_passes_the_thread_and_its_flag_to_the_agents_with_the_demo_settings(flag):
    run = Run()
    seen: list[dict] = []

    def agents(argv, env):
        run.calls.append(("agents", *argv))
        seen.append(dict(env))
        return 0, "t"

    run.run_agents = agents

    assert run.main(["resume", "abc123", *flag]) == 0

    assert run.calls == [("agents", "resume", "abc123", *flag)]
    assert seen[0]["NEO4J_URI"] == "bolt://localhost:7688"
    assert "csearch_path%3Ddemo" in seen[0]["CHECKPOINTER_DSN"]


def test_req_75_resume_rejects_approve_together_with_reject():
    run = Run()

    with pytest.raises(SystemExit) as stop:
        run.main(["resume", "abc", "--approve", "--reject"])

    assert stop.value.code == 2
    assert run.calls == []


def test_req_75_env_demo_holds_no_secret_and_points_at_the_demo_services():
    values = dict(
        line.split("=", 1) for line in (ROOT / ".env.demo").read_text("utf-8").splitlines()
        if "=" in line and not line.startswith("#")
    )

    assert values["VAULT_PATH"] == "demo/vault"
    assert values["NEO4J_URI"].endswith(":7688")
    assert not {"LLM_GATEWAY_KEY", "GITHUB_TOKEN", "OPENALEX_API_KEY", "EXA_API_KEY"} & values.keys()


def test_req_75_the_default_agents_runner_keeps_the_output_and_returns_the_thread_id(monkeypatch, capsys):
    import agents.__main__ as agents_cli

    def fake_main(argv, env, resume_command="python -m agents resume"):
        print("thread: 0123abcd", flush=True)
        print(f"decide with: {resume_command} 0123abcd")
        print("waiting for approval")
        return 0

    monkeypatch.setattr(agents_cli, "main", fake_main)

    assert demo._run_agents(["ask", "q", "--no-prompt"], {}) == (0, "0123abcd")
    out = capsys.readouterr().out
    assert "waiting for approval" in out
    assert "decide with: python scripts/demo.py resume 0123abcd" in out   # .env.demo, not .env
