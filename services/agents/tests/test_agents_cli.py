"""`python -m agents` through its public seam: `main(argv, env, build, prompt)` over fakes (design §8)."""

import io
import json
import sys

from langgraph.checkpoint.memory import InMemorySaver

from agents.__main__ import main
from agents.graph import ResearchAgent
from agents.settings import AgentSettings
from agents.wiring import AgentRuntime
from researchadapters.gateway_llm import GatewayRequestError, GatewayUnavailable
from researchcore.answering import Answerer
from researchcore.indexing import EmbeddedChunk
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.ports import Completion, Page, SearchResult
from researchcore.research.ask import AskSteps
from researchcore.research.audit import FactAuditor
from researchcore.research.deep import DeepSteps, build_research_messages
from researchcore.research.web import WebResearcher
from researchcore.retrieval.vector import VectorRetriever
from researchcore.testing import (
    FakeClock,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeNoteWriter,
    FakePageFetcher,
    FakeVectorStore,
    FakeWebSearch,
    ScriptedLLM,
)

QUESTION = "What is Neo4j?"
TEXT = "Neo4j is a graph database."
PATH = "Research/2027-01-15 what is neo4j.md"
KEY = "sk-very-secret"
ENV = {"VAULT_PATH": "/vault", "LLM_GATEWAY_KEY": KEY}
SUPPORTED = json.dumps({"supported": True, "reason": "the text says so"})
ANSWER = json.dumps({"insufficient_evidence": False, "claims": [{"text": TEXT, "citations": [1]}]})
URL = "https://docs.test/cypher"
PLAN = json.dumps({"covered": ["what Neo4j is"], "queries": ["q"]})
PASSAGES = json.dumps({"relevant": True, "passages": ["Cypher is the query language of Neo4j."]})
DEEP_DRAFT = json.dumps(
    {
        "insufficient_evidence": False,
        "claims": [{"text": TEXT, "citations": [1]}, {"text": "Cypher queries Neo4j.", "citations": [2]}],
    }
)
DEEP_REPLIES = (PLAN, PASSAGES, DEEP_DRAFT, SUPPORTED, SUPPORTED)
TOPIC = "Neo4j"
DEEP_PATH = "Research/2027-01-15 neo4j.md"


class Rig:
    """The CLI wired over fakes. The saver outlives each `main` call, like Postgres outlives a process."""

    def __init__(self, *replies, failing=None):
        self.search = FakeWebSearch({"q": [SearchResult(URL, "Cypher docs", "snippet")]}, failing=failing)
        self.fetcher = FakePageFetcher({URL: Page(URL, "Cypher docs", "Cypher is the query language.")})
        self.llm, self.saver, self.writer = ScriptedLLM(*replies), InMemorySaver(), FakeNoteWriter("Research")
        self.modes: list[str] = []
        self.vectors = FakeVectorStore()
        text = TEXT
        self.vectors.upsert(
            [EmbeddedChunk("c1", "A.md#Intro", "A.md", "Intro", "h", text, (1.0,) * FakeEmbedder.dim)]
        )

    def build(self, settings):
        gateway = VaultAwareLLM(self.llm, CloudPolicy(consent=True))
        retriever = VectorRetriever(self.vectors, FakeEmbedder())
        auditor = FactAuditor(FakeGraphQuery(FakeGraphStore(), self.vectors), gateway, "judge")
        steps = AskSteps(
            retriever,
            Answerer(gateway, "smart"),
            auditor,
            FakeClock(1_800_000_000.0),
            llm=gateway,
        )
        deep = DeepSteps(
            steps,
            retriever,
            WebResearcher(self.search, self.fetcher, gateway, "extract"),
            Answerer(gateway, "smart", build=build_research_messages),
            auditor,
            gateway,
            planner_alias="fast",
            consent=True,
        )
        agent = ResearchAgent(steps, self.writer, self.saver, "Research", deep=deep)
        return AgentRuntime(agent=agent, use_mode=self.modes.append, close=lambda: None)

    def run(self, capsys, *argv, said="n", env=ENV):
        code = main(list(argv), env=env, build=self.build, prompt=lambda _text: said)
        captured = capsys.readouterr()
        return code, captured.out, captured.err


def test_req_53_ask_shows_the_note_and_path_then_writes_when_approved(capsys):
    rig = Rig(ANSWER, SUPPORTED)

    code, out, _ = rig.run(capsys, "ask", QUESTION, said="y")

    assert code == 0
    assert out.startswith("thread: ")
    assert TEXT in out
    assert f"path: {PATH}" in out
    assert f"written: {PATH}" in out
    assert list(rig.writer.notes) == ["2027-01-15 what is neo4j.md"]


def test_req_53_ask_rejected_writes_nothing_and_ends_the_thread(capsys):
    rig = Rig(ANSWER, SUPPORTED)

    code, out, _ = rig.run(capsys, "ask", QUESTION, said="")  # anything but y or yes rejects
    thread = out.splitlines()[0].removeprefix("thread: ")

    assert code == 0
    assert "rejected: nothing written" in out
    assert rig.writer.notes == {}
    _, pending, _ = rig.run(capsys, "pending")
    assert thread not in pending


def test_req_53_no_prompt_leaves_the_thread_pending_and_resume_approve_writes_it(capsys):
    rig = Rig(ANSWER, SUPPORTED)

    code, out, _ = rig.run(capsys, "ask", QUESTION, "--no-prompt")
    thread = out.splitlines()[0].removeprefix("thread: ")

    assert code == 0
    assert f"python -m agents resume {thread}" in out
    assert rig.writer.notes == {}
    _, pending, _ = rig.run(capsys, "pending")
    assert thread in pending
    assert QUESTION in pending

    code, out, _ = rig.run(capsys, "resume", thread, "--approve")

    assert code == 0
    assert f"written: {PATH}" in out
    assert len(rig.llm.calls) == 2  # no step repeated (REQ-54)


def test_req_54_resume_without_a_flag_shows_the_note_and_asks(capsys):
    rig = Rig(ANSWER, SUPPORTED)
    thread = rig.run(capsys, "ask", QUESTION, "--no-prompt")[1].splitlines()[0].removeprefix("thread: ")

    code, out, _ = rig.run(capsys, "resume", thread, said="no")

    assert code == 0
    assert TEXT in out
    assert "rejected: nothing written" in out
    assert rig.writer.notes == {}


def test_req_54_resume_of_an_unknown_thread_exits_2(capsys):
    code, _, err = Rig().run(capsys, "resume", "nope", "--approve")

    assert code == 2
    assert "unknown thread" in err


def test_req_07_gateway_failure_exits_3_names_the_thread_and_a_later_resume_completes(capsys):
    rig = Rig(ANSWER, GatewayUnavailable("quota exhausted"), SUPPORTED)

    code, out, err = rig.run(capsys, "ask", QUESTION, said="y")
    thread = out.splitlines()[0].removeprefix("thread: ")

    assert code == 3
    expected = f"LLM gateway unavailable (quota exhausted); resume with: python -m agents resume {thread}"
    assert f"error: {expected}" in err
    assert "written" not in out
    assert rig.writer.notes == {}
    assert KEY not in out + err

    code, out, _ = rig.run(capsys, "resume", thread, "--approve")

    assert code == 0
    assert f"written: {PATH}" in out
    assert len(rig.llm.calls) == 3  # the draft was not redone (REQ-54)


def test_req_07_resume_that_hits_the_gateway_again_exits_3(capsys):
    rig = Rig(ANSWER, GatewayUnavailable("down"), GatewayUnavailable("still down"))
    thread = rig.run(capsys, "ask", QUESTION)[1].splitlines()[0].removeprefix("thread: ")

    code, _, err = rig.run(capsys, "resume", thread, "--approve")

    assert code == 3
    assert f"resume with: python -m agents resume {thread}" in err


def test_req_53_missing_gateway_key_exits_2_naming_the_variable_and_never_prints_a_value(capsys):
    rig = Rig()

    code, out, err = rig.run(capsys, "ask", QUESTION, env={"VAULT_PATH": "/vault", "NEO4J_PASSWORD": KEY})

    assert code == 2
    assert "LLM_GATEWAY_KEY" in err
    assert KEY not in out + err
    assert rig.llm.calls == []


def test_req_53_missing_vault_path_exits_2_naming_the_variable(capsys):
    code, _, err = Rig().run(capsys, "pending", env={})

    assert code == 2
    assert "VAULT_PATH" in err


def test_req_53_settings_repr_hides_the_gateway_key():
    settings = AgentSettings.from_env(ENV)

    assert settings.gateway_key == KEY
    assert KEY not in repr(settings)


def test_req_53_mode_flag_reaches_the_build_and_defaults_to_ask_retrieval(capsys):
    rig = Rig(ANSWER, SUPPORTED, ANSWER, SUPPORTED)

    rig.run(capsys, "ask", QUESTION, "--mode", "global")
    rig.run(capsys, "ask", QUESTION, env={**ENV, "ASK_RETRIEVAL": "vector"})

    assert rig.modes == ["global", "vector"]


def test_req_54_resume_continues_with_the_retrieval_mode_of_the_thread(capsys):
    rig = Rig(ANSWER, SUPPORTED)
    thread = rig.run(capsys, "ask", QUESTION, "--mode", "local+tags", "--no-prompt")[1].split()[1]

    rig.run(capsys, "resume", thread, "--reject")

    assert rig.modes == ["local+tags", "local+tags"]


def test_req_52_degraded_steps_are_shown_before_the_prompt(capsys):
    mock = Completion(ANSWER, "mock", "mock-model", True, 10, 5)
    rig = Rig(mock, SUPPORTED)

    _, out, _ = rig.run(capsys, "ask", QUESTION, "--no-prompt")

    assert "degraded steps: draft" in out


def test_req_07_a_rejected_key_exits_2_with_a_hint_and_keeps_the_thread(capsys):
    rig = Rig(GatewayRequestError(401, "invalid_api_key", "Incorrect API key provided."), ANSWER, SUPPORTED)

    code, out, err = rig.run(capsys, "ask", QUESTION, said="y")
    thread = out.splitlines()[0].removeprefix("thread: ")

    assert code == 2
    assert "401 invalid_api_key" in err and "LLM_GATEWAY_KEY" in err
    assert f"resume with: python -m agents resume {thread}" in err
    assert "Traceback" not in err and KEY not in out + err and rig.writer.notes == {}


def test_req_07_a_request_the_gateway_rejects_for_another_reason_does_not_blame_the_key(capsys):
    error = GatewayRequestError(400, "invalid_request", "groq: Failed to generate JSON.")
    rig = Rig(error, ANSWER, SUPPORTED)

    code, out, err = rig.run(capsys, "ask", QUESTION, said="y")
    thread = out.splitlines()[0].removeprefix("thread: ")

    assert code == 2
    assert "400 invalid_request" in err and "LLM_GATEWAY_KEY" not in err
    assert f"resume with: python -m agents resume {thread}" in err


def thread_of(out):
    return out.splitlines()[0].removeprefix("thread: ")


def test_req_67_research_previews_the_note_and_path_then_writes_when_approved(capsys):
    rig = Rig(*DEEP_REPLIES)

    code, out, _ = rig.run(capsys, "research", TOPIC, said="y")

    assert code == 0
    assert out.startswith("thread: ")
    assert f"{TEXT} [[A#Intro]]" in out
    assert f"Cypher queries Neo4j. [Cypher docs]({URL})" in out
    assert f"path: {DEEP_PATH}" in out
    assert f"written: {DEEP_PATH}" in out
    assert list(rig.writer.notes) == ["2027-01-15 neo4j.md"]
    assert rig.search.queries == ["q"]  # it ran the deep-research mode, not `ask`


def test_req_67_research_rejected_writes_nothing(capsys):
    rig = Rig(*DEEP_REPLIES)

    code, out, _ = rig.run(capsys, "research", TOPIC, said="n")

    assert code == 0
    assert "rejected: nothing written" in out
    assert rig.writer.notes == {}


def test_req_67_no_prompt_leaves_a_deep_research_thread_pending_and_resume_completes_it(capsys):
    rig = Rig(*DEEP_REPLIES)

    code, out, _ = rig.run(capsys, "research", TOPIC, "--no-prompt")
    thread = thread_of(out)

    assert code == 0
    assert f"python -m agents resume {thread}" in out
    assert rig.writer.notes == {}
    _, pending, _ = rig.run(capsys, "pending")
    assert f"{thread}	{TOPIC}" in pending

    code, out, _ = rig.run(capsys, "resume", thread, "--approve")

    assert code == 0
    assert f"written: {DEEP_PATH}" in out
    assert len(rig.llm.calls) == 5  # no step repeated (REQ-54)


def test_req_67_mode_flag_reaches_the_build_and_defaults_to_ask_retrieval(capsys):
    rig = Rig(*DEEP_REPLIES, *DEEP_REPLIES)

    rig.run(capsys, "research", TOPIC, "--mode", "global", "--no-prompt")
    rig.run(capsys, "research", TOPIC, "--no-prompt", env={**ENV, "ASK_RETRIEVAL": "vector"})

    assert rig.modes == ["global", "vector"]


def test_req_67_research_without_the_gateway_key_exits_2_naming_the_command_and_variable(capsys):
    rig = Rig()

    code, _, err = rig.run(capsys, "research", TOPIC, env={"VAULT_PATH": "/vault"})

    assert code == 2
    assert "research calls the LLM gateway" in err and "LLM_GATEWAY_KEY" in err
    assert rig.llm.calls == []


def test_req_67_gateway_failures_in_research_exit_like_ask_and_name_the_thread(capsys):
    rig = Rig(PLAN, GatewayUnavailable("quota exhausted"))

    code, out, err = rig.run(capsys, "research", TOPIC, said="y")

    assert code == 3
    resume = f"python -m agents resume {thread_of(out)}"
    expected = f"LLM gateway unavailable (quota exhausted); resume with: {resume}"
    assert f"error: {expected}" in err

    rig = Rig(GatewayRequestError(401, "invalid_api_key", "Incorrect API key provided."))

    code, out, err = rig.run(capsys, "research", TOPIC, said="y")

    assert code == 2
    assert "401 invalid_api_key" in err and "LLM_GATEWAY_KEY" in err
    assert f"resume with: python -m agents resume {thread_of(out)}" in err
    assert rig.writer.notes == {}


def test_req_67_the_preview_names_the_degraded_providers_and_ask_never_does(capsys):
    rig = Rig(PLAN, ANSWER, SUPPORTED, failing={"q"})

    _, out, _ = rig.run(capsys, "research", TOPIC, "--no-prompt")

    assert "degraded providers: searxng" in out
    assert "degraded steps: web_researcher" in out

    _, out, _ = Rig(ANSWER, SUPPORTED).run(capsys, "ask", QUESTION, "--no-prompt")

    assert "degraded providers" not in out


def test_req_67_settings_default_and_read_the_planner_extract_and_search_values():
    defaults = AgentSettings.from_env(ENV)
    custom = AgentSettings.from_env(
        {**ENV, "PLANNER_ALIAS": "tiny", "EXTRACT_ALIAS": "reader", "SEARXNG_URL": "http://search:8080"}
    )

    assert (defaults.planner_alias, defaults.extract_alias) == ("fast", "extract")
    assert defaults.searxng_url == "http://localhost:8888"
    assert (custom.planner_alias, custom.extract_alias, custom.searxng_url) == (
        "tiny",
        "reader",
        "http://search:8080",
    )


def test_the_gateway_retry_delays_default_to_30_60_120_seconds_when_the_variable_is_unset():
    assert AgentSettings.from_env(ENV).gateway_retry_delays == (30, 60, 120)


def test_an_empty_gateway_retry_delays_variable_means_no_retry():
    assert AgentSettings.from_env({**ENV, "LLM_GATEWAY_RETRY_DELAYS": ""}).gateway_retry_delays == ()
    assert AgentSettings.from_env({**ENV, "LLM_GATEWAY_RETRY_DELAYS": "  "}).gateway_retry_delays == ()


def test_the_gateway_retry_delays_are_read_as_comma_separated_seconds():
    settings = AgentSettings.from_env({**ENV, "LLM_GATEWAY_RETRY_DELAYS": "5, 10"})

    assert settings.gateway_retry_delays == (5.0, 10.0)


def test_req_67_a_note_a_redirected_windows_stdout_cannot_encode_is_still_shown_and_decided(monkeypatch):
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))  # `> file` on Windows
    rig = Rig(*DEEP_REPLIES)

    code = main(["research", f"{TOPIC} → 漢字"], env=ENV, build=rig.build, prompt=lambda _text: "y")

    sys.stdout.flush()
    out = raw.getvalue().decode("utf-8")
    assert code == 0
    assert "→ 漢字" in out
    assert "written: " in out


def test_req_53_a_caller_names_its_own_resume_command_in_every_hint(capsys):
    rig = Rig(ANSWER, GatewayUnavailable("down"))
    resume = "python scripts/demo.py resume"

    def run(*argv):
        code = main(list(argv), env=ENV, build=rig.build, prompt=lambda _text: "n", resume_command=resume)
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    code, out, err = run("ask", QUESTION, "--no-prompt")
    thread = out.splitlines()[0].removeprefix("thread: ")

    assert code == 3
    assert f"resume with: {resume} {thread}" in err
    assert "python -m agents" not in out + err

    rig = Rig(ANSWER, SUPPORTED)
    _, out, _ = run("ask", QUESTION, "--no-prompt")
    thread = out.splitlines()[0].removeprefix("thread: ")

    assert f"decide with: {resume} {thread}" in out
    assert "python -m agents" not in out
