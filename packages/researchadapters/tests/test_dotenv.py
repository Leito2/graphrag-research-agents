from researchadapters.dotenv import environment


def test_dotenv_values_fill_in_and_the_real_environment_wins(tmp_path):
    (tmp_path / ".env").write_text(
        "# comment\n\nRESEARCH_OUTPUT_DIR=99 - Research Agent\nLLM_GATEWAY_KEY=from-file\n"
        'QUOTED="a b"\nEMPTY=\n',
        encoding="utf-8",
    )
    env = environment(tmp_path / ".env", {"LLM_GATEWAY_KEY": "from-shell", "OTHER": "x"})
    assert env["RESEARCH_OUTPUT_DIR"] == "99 - Research Agent"
    assert env["LLM_GATEWAY_KEY"] == "from-shell" and env["OTHER"] == "x"
    assert env["QUOTED"] == "a b" and env["EMPTY"] == ""


def test_a_missing_dotenv_file_leaves_the_environment_as_is(tmp_path):
    assert environment(tmp_path / ".env", {"A": "1"}) == {"A": "1"}
