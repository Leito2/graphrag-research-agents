import json

import pytest

from researchcore.eval.questions import (
    TARGET_MIX,
    MixOutOfRange,
    Question,
    ReviewPending,
    apply_reviews,
    check_mix,
    generate_set,
    model_family,
    plan_counts,
    require_reviewed,
    review_sample,
)
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.ports import Completion
from researchcore.testing import ScriptedLLM


def notes(n: int = 12) -> dict[str, str]:
    """Two folders of linked notes, long enough to ask about."""
    out = {}
    for i in range(n):
        folder = "Databases" if i < n // 2 else "Agents"
        out[f"{folder}/N{i}.md"] = (
            f"# N{i}\n#topic{i % 3}\nN{i} explains idea {i} in depth. See [[N{(i + 1) % n}]].\n"
        )
    return out


def answering_llm(count: int) -> tuple[ScriptedLLM, VaultAwareLLM]:
    llm = ScriptedLLM(provider="groq", model="openai/gpt-oss-20b")
    llm.queue(*[json.dumps({"question": f"Question {i}?", "answer": f"Answer {i}."}) for i in range(count)])
    return llm, VaultAwareLLM(llm, CloudPolicy(consent=True))


def test_req_28_mix_within_five_points():
    counts = plan_counts(300)
    assert counts == {"one_hop": 90, "multi_hop": 90, "comparison": 45, "global": 30, "unanswerable": 45}
    assert sum(plan_counts(37).values()) == 37
    ok = [Question(str(i), t, "q", "a", ()) for t, n in plan_counts(40).items() for i in range(n)]
    check_mix(ok)
    skewed = [Question(str(i), "one_hop", "q", "a", ()) for i in range(30)] + ok[:10]
    with pytest.raises(MixOutOfRange, match="one_hop"):
        check_mix(skewed)
    assert abs(sum(TARGET_MIX.values()) - 1) < 1e-9


def test_generation_follows_the_plan_and_records_type_sources_and_generator():
    llm, client = answering_llm(40)
    questions = generate_set(
        notes(),
        hidden_pairs=set(),
        llm=client,
        alias="fast",
        total=20,
        seed=5,
        answer_family="gemma",
        is_covered=lambda q: False,
    )
    by_type = {t: [q for q in questions if q.type == t] for t in TARGET_MIX}
    assert {t: len(qs) for t, qs in by_type.items()} == plan_counts(20)
    assert all(len(q.sources) == 1 for q in by_type["one_hop"])
    assert all(2 <= len(q.sources) <= 3 for q in by_type["multi_hop"])
    assert all(len(q.sources) == 2 for q in by_type["comparison"])
    assert all(q.expected == "insufficient evidence" and not q.sources for q in by_type["unanswerable"])
    assert all(q.generator == "fast:groq:openai/gpt-oss-20b" for q in questions)
    assert len({q.id for q in questions}) == 20
    assert all(call["alias"] == "fast" and call["json_schema"] for call in llm.calls)


def test_multi_hop_chains_never_use_a_hidden_link():
    _, client = answering_llm(40)
    hidden = {(f"Databases/N{i}.md", f"Databases/N{i + 1}.md") for i in range(5)}
    questions = generate_set(
        notes(),
        hidden_pairs=hidden,
        llm=client,
        alias="fast",
        total=20,
        seed=5,
        answer_family="gemma",
        is_covered=lambda q: False,
    )
    for q in (q for q in questions if q.type == "multi_hop"):
        assert not any(pair in hidden for pair in zip(q.sources, q.sources[1:], strict=False))


def test_req_29_generator_family_differs_from_answerer():
    assert model_family("gemma-4-31b-it") == model_family("gemma3:1b") == "gemma"
    assert model_family("openai/gpt-oss-20b") == "gpt-oss" and model_family("qwen3:1.7b") == "qwen"
    llm = ScriptedLLM()
    same = Completion('{"question": "q?", "answer": "a."}', "ollama", "gemma3:1b", True, 1, 1)
    llm.queue(*[same] * 60)
    questions = generate_set(
        notes(),
        set(),
        VaultAwareLLM(llm, CloudPolicy(consent=True)),
        "fast",
        total=10,
        seed=1,
        answer_family="gemma",
        is_covered=lambda q: False,
    )
    assert questions == []  # a fallback to the answerer's family is never kept


def test_unanswerable_questions_must_not_be_covered_by_the_index():
    _, client = answering_llm(60)
    questions = generate_set(
        notes(),
        set(),
        client,
        "fast",
        total=20,
        seed=2,
        answer_family="gemma",
        is_covered=lambda q: q.endswith("1?"),
    )
    assert all(not q.question.endswith("1?") for q in questions if q.type == "unanswerable")


def sample_set() -> list[Question]:
    return [Question(f"{t}-{i}", t, f"q{i}", "a", ()) for t, n in plan_counts(100).items() for i in range(n)]


def test_req_30_metrics_blocked_until_sample_reviewed():
    questions = sample_set()
    sample = review_sample(questions, seed=4)
    assert len(sample) == 10 and {q.split("-")[0] for q in sample} == set(TARGET_MIX)  # every type
    assert review_sample(questions, seed=4) == sample
    with pytest.raises(ReviewPending, match="9 of 10"):
        require_reviewed(sample, {sample[0]: "ok"})
    require_reviewed(sample, dict.fromkeys(sample, "ok"))


def test_req_31_rejected_questions_excluded_and_rates_reported():
    questions = sample_set()
    sample = review_sample(questions, seed=4)
    verdicts = dict.fromkeys(sample, "ok")
    rejected = [q for q in sample if q.startswith("one_hop")][0]
    verdicts[rejected] = "ambiguous"
    kept, rates = apply_reviews(questions, verdicts)
    assert rejected not in {q.id for q in kept} and len(kept) == 99
    assert rates["one_hop"] == pytest.approx(1 / sum(q.startswith("one_hop") for q in sample))
    assert rates["comparison"] == 0


def test_req_28_a_mix_out_of_range_names_the_count_of_every_type():
    skewed = [Question(str(i), "one_hop", "q", "a", ()) for i in range(7)] + [
        Question("m", "multi_hop", "q", "a", ()),
        Question("g", "global", "q", "a", ()),
    ]
    with pytest.raises(MixOutOfRange) as error:
        check_mix(skewed)
    assert "counts: one_hop 7, multi_hop 1, comparison 0, global 1, unanswerable 0 (of 9)" in str(error.value)


def test_unanswerable_retries_ask_for_a_different_far_field_each_time():
    # a deterministic local model repeats itself on one prompt: a covered question would come back every time
    llm, client = answering_llm(0)
    llm.queue(*[json.dumps({"question": "Covered?"})] * 30)
    generate_set(
        {"Databases/N0.md": "# N0\n"},
        set(),
        client,
        "fast",
        total=7,  # one unanswerable question wanted, so up to three attempts
        seed=2,
        answer_family="gemma",
        is_covered=lambda q: True,
    )
    prompts = [
        c["messages"][-1]["content"]
        for c in llm.calls
        if c["json_schema"]
        == {"type": "object", "required": ["question"], "properties": {"question": {"type": "string"}}}
    ]
    assert len(prompts) == 3
    assert len(set(prompts)) == 3
    assert all("Pick the topic from this field:" in p for p in prompts)


@pytest.mark.parametrize(
    "deictic",
    [
        "How does the first note differ from the second note?",
        "What does Note 05 add to the capstone project?",
        "What are the main themes of this folder?",
        "What is one of the key skills in this course?",
        "According to the note, what is X?",
        "¿Cómo se diferencian según los contenidos de estos dos notas?",
        "¿Qué agrega la primera nota frente a la segunda nota?",
        "¿Cómo se aplica la memoria en el agente descrito en la nota 05?",
        "¿Cuáles son los temas principales de esta carpeta?",
        "¿Qué habilidad clave enseña este curso?",
    ],
)
def test_a_question_that_leans_on_the_notes_it_was_written_from_is_dropped(deictic):
    llm = ScriptedLLM(provider="groq", model="openai/gpt-oss-20b")
    llm.queue(
        json.dumps({"question": deictic, "answer": "A."}),
        json.dumps({"question": "How does N3 explain idea 3?", "answer": "In depth."}),
    )
    questions = generate_set(
        notes(),
        hidden_pairs=set(),
        llm=VaultAwareLLM(llm, CloudPolicy(consent=True)),
        alias="fast",
        total=1,
        seed=5,
        answer_family="gemma",
        is_covered=lambda q: False,
    )
    assert [q.question for q in questions] == ["How does N3 explain idea 3?"]
    assert "self-contained" in llm.calls[0]["messages"][1]["content"]
