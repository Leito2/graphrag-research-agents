import pytest

from ingest.__main__ import main
from ingest.settings import Settings
from ingest.wiring import Runtime
from researchcore.indexing import Indexer
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.testing import (
    FakeClock,
    FakeCommunityStore,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeVault,
    FakeVectorStore,
    ScriptedLLM,
)
from researchcore.vault import IndexPolicy

KEY = "gw_agents-p4_topsecret"
NOTES = {
    "Area/A.md": "# A\nSee [[B]] and [[C]].",
    "Area/B.md": "# B\nLinks back to [[A]].",
    "Area/C.md": "# C\nAlso [[A]].",
    "Lonely.md": "# Lonely\nNo links.",
}


@pytest.fixture
def world():
    graph, vectors, embedder = FakeGraphStore(), FakeVectorStore(), FakeEmbedder()
    indexer = Indexer(FakeVault(NOTES), graph, vectors, embedder, FakeClock(), IndexPolicy())
    indexer.full_index()
    communities = FakeCommunityStore(graph)  # one store for both runs: the live index persists summaries
    llm = ScriptedLLM("The A, B and C notes form one topic.", provider="groq", model="openai/gpt-oss-20b")

    def build(settings):
        return Runtime(
            settings=settings,
            indexer=indexer,
            close=lambda: None,
            vault_llm=lambda: VaultAwareLLM(llm, CloudPolicy(consent=True)),
            community_tools=lambda: (communities, FakeGraphQuery(graph, vectors), embedder),
        )

    return build, llm


def test_req_56_summarizes_on_the_first_run_and_reuses_on_the_second(world, capsys):
    build, llm = world
    env = {"VAULT_PATH": "/vault", "LLM_GATEWAY_KEY": KEY}
    code = main(["communities"], env=env, build=build)
    out = capsys.readouterr().out
    assert code == 0 and "communities: 1; summarized 1, reused 0, failed 0" in out
    assert KEY not in out  # the key never reaches stdout
    code = main(["communities"], env=env, build=build)
    out = capsys.readouterr().out
    assert code == 0 and "communities: 1; summarized 0, reused 1, failed 0" in out
    assert len(llm.calls) == 1 and llm.calls[0]["alias"] == "extract"


def test_req_56_a_missing_key_exits_2_and_names_the_variable(world, capsys):
    def must_not_build(settings):
        raise AssertionError("the runtime must not be built without a gateway key")

    code = main(["communities"], env={"VAULT_PATH": "/vault", "LLM_GATEWAY_KEY": "  "}, build=must_not_build)
    err = capsys.readouterr().err
    assert code == 2 and "LLM_GATEWAY_KEY" in err


def test_req_56_the_other_commands_run_without_a_gateway_key(world, capsys):
    build, llm = world
    code = main(["full"], env={"VAULT_PATH": "/vault"}, build=build)
    assert code == 0 and "indexed" in capsys.readouterr().out and llm.calls == []


def test_req_56_gateway_settings_are_optional_and_the_key_is_never_repr_ed():
    s = Settings.from_env({"VAULT_PATH": "/v", "LLM_GATEWAY_KEY": KEY})
    assert s.gateway_url == "http://localhost:8080/v1" and s.gateway_key == KEY
    assert (s.summary_alias, s.local_alias, s.consent) == ("extract", "smart_local", False)
    assert KEY not in repr(s)
    assert Settings.from_env({"VAULT_PATH": "/v"}).gateway_key == ""
