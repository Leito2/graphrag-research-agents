from researchcore.vault import LinkResolver


def test_resolver_path_then_basename_case_insensitive():
    r = LinkResolver(["A/B/Neo4j.md", "A/Neo4j.md", "C/Spark Streaming.md"])
    assert r.resolve("A/B/Neo4j") == "A/B/Neo4j.md"            # exact vault path
    assert r.resolve("neo4j") == "A/Neo4j.md"                  # basename, shortest path wins
    assert r.resolve("spark streaming.md") == "C/Spark Streaming.md"
    assert r.resolve("Missing Note") is None                   # becomes a MissingNote (a gap)
    assert r.resolve_folder("a/b") == "A/B"                    # link to a course folder


def test_relative_links_and_dotted_titles():
    r = LinkResolver(["06 - LLMs/15 - MCP/00 - Welcome.md", "06 - LLMs/18 - LangGraph/LangGraph v0.2.md"])
    src = "06 - LLMs/18 - LangGraph/01 - Intro.md"
    assert r.resolve("../15 - MCP/00 - Welcome.md", source=src) == "06 - LLMs/15 - MCP/00 - Welcome.md"
    assert r.resolve("./LangGraph v0.2", source=src) == "06 - LLMs/18 - LangGraph/LangGraph v0.2.md"
    assert r.resolve("LangGraph v0.2") == "06 - LLMs/18 - LangGraph/LangGraph v0.2.md"
    assert r.resolve_folder("../15 - MCP", source=src) == "06 - LLMs/15 - MCP"
    assert r.resolve("../../../outside.md", source=src) is None          # never escapes the vault


def test_req_17_classify_tells_note_folder_and_missing_apart():
    r = LinkResolver(["06 - LLMs/Neo4j.md", "06 - LLMs/Spark.md"])
    assert r.classify("neo4j") == ("note", "06 - LLMs/Neo4j.md")
    assert r.classify("06 - llms") == ("folder", "06 - LLMs")
    assert r.classify("Nothing Here") == ("missing", None)


def test_req_17_attachments_resolve_by_basename_or_path():
    r = LinkResolver(["A/Note.md"], attachments=["A/img/diagram.png", "B/paper.pdf"])
    assert r.classify("diagram.png") == ("attachment", "A/img/diagram.png")
    assert r.classify("B/paper.pdf") == ("attachment", "B/paper.pdf")
    assert r.classify("DIAGRAM.PNG") == ("attachment", "A/img/diagram.png")
    assert r.classify("other.png") == ("missing", None)


def test_req_17_links_to_excluded_notes_are_not_gaps():
    r = LinkResolver(["A/Public.md"], excluded=["Secret/Diary.md", "A/Private Idea.md"])
    assert r.classify("Secret/Diary") == ("excluded", "Secret/Diary.md")
    assert r.classify("diary") == ("excluded", "Secret/Diary.md")          # by basename
    assert r.classify("Secret") == ("excluded", "Secret")                  # folder holding excluded notes
    assert r.classify("Public") == ("note", "A/Public.md")                 # real notes are unaffected
    assert r.classify("Ghost") == ("missing", None)


def test_req_17_a_live_note_beats_an_excluded_one_with_the_same_name():
    r = LinkResolver(["A/Diary.md"], excluded=["Secret/Diary.md"])
    assert r.classify("diary") == ("note", "A/Diary.md")


def test_req_02_links_with_the_old_name_follow_a_renamed_note():
    r = LinkResolver(["Course/New Name.md"], previous={"course/old name": "Course/New Name.md"})
    assert r.classify("Course/Old Name") == ("note", "Course/New Name.md")
    assert r.classify("old name") == ("note", "Course/New Name.md")        # by old basename
    assert r.classify("Unrelated") == ("missing", None)


def test_req_02_an_exact_path_beats_the_previous_path_map():
    r = LinkResolver(["Course/Old Name.md", "Course/New Name.md"],
                     previous={"course/old name": "Course/New Name.md"})
    assert r.classify("Course/Old Name") == ("note", "Course/Old Name.md")
    assert r.classify("old name") == ("note", "Course/Old Name.md")        # live note beats the ghost


def test_req_02_link_key_is_lowercase_path_without_extension_plus_basename():
    r = LinkResolver([])
    assert r.link_key("A/B/Neo4j.md") == ("a/b/neo4j", "neo4j")
    assert r.link_key("Neo4j") == ("neo4j", "neo4j")
    assert r.link_key("LangGraph v0.2") == ("langgraph v0.2", "langgraph v0.2")   # dot is not an extension
    relative = r.link_key("../15 - MCP/Welcome", source="06/18 - LG/Intro.md")
    assert relative == ("06/15 - mcp/welcome", "welcome")
    assert r.link_key("../../../outside", source="A/B.md") == ("", "outside")      # never escapes the vault


def test_req_02_previous_path_to_a_note_that_no_longer_exists_is_a_gap():
    r = LinkResolver(["Course/Other.md"], previous={"course/old name": "Course/Deleted.md"})
    assert r.classify("old name") == ("missing", None)
