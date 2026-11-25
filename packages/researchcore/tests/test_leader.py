from researchcore.research.contracts import AuditFinding, ResearchNote, ResearchState
from researchcore.research.leader import next_step


def state(**kw) -> ResearchState:
    kw.setdefault("mode", "deep-research")  # default mode is "ask"; these tests pin deep-research rules
    return ResearchState(question="q", thread_id="t", **kw)


HIGH = AuditFinding(kind="outdated", evidence_ids=("e1", "e2"), severity="high")
def test_req_14_deep_research_planning_goes_to_vault_analyst():
    assert next_step(state(status="planning")) == "vault_analyst"


def test_req_14_deep_research_analyzed_goes_to_planner():
    assert next_step(state(status="analyzed")) == "planner"


def test_req_14_deep_research_planned_goes_to_web_researcher():
    assert next_step(state(status="planned")) == "web_researcher"


def test_req_14_deep_research_researching_goes_to_draft():
    assert next_step(state(status="researching")) == "draft"


def test_req_14_deep_research_synthesizing_goes_to_fact_auditor():
    assert next_step(state(status="synthesizing")) == "fact_auditor"


def test_req_65_deep_research_open_high_finding_below_bound_goes_to_targeted():
    assert next_step(state(status="auditing", findings=[HIGH], iteration=1)) == "targeted"


def test_req_65_deep_research_loop_bound_goes_to_finalize():
    bound = state(status="auditing", findings=[HIGH], iteration=3, max_iterations=3)
    assert next_step(bound) == "finalize"


def test_req_14_deep_research_low_or_resolved_findings_go_to_finalize():
    low = HIGH.model_copy(update={"severity": "low"})
    done = HIGH.model_copy(update={"resolved": True})
    assert next_step(state(status="auditing", findings=[low, done])) == "finalize"


def test_req_14_deep_research_nothing_is_written_without_human_approval():
    assert next_step(state(status="awaiting_human")) == "human"
    assert next_step(state(status="awaiting_human", approved=True)) == "writer"
    assert next_step(state(status="awaiting_human", approved=False)) == "end"


def test_req_14_deep_research_done_or_error_goes_to_end():
    assert next_step(state(status="done")) == "end"
    assert next_step(state(status="error")) == "end"


def test_req_14_other_modes_without_nodes_go_to_end():
    for mode in ("staleness-audit", "gap-map", "study-plan"):
        assert next_step(state(mode=mode, status="planning")) == "end"


def test_ask_contract_defaults_and_single_evidence_unsupported_finding():
    s = state()
    assert (s.retrieval_mode, s.models, s.degraded_steps, s.created_at) == ("local", [], [], "")
    note = ResearchNote(title="t", mode="ask", body=None, confidence="high")
    assert (note.question, note.removed_claims) == ("", [])
    finding = AuditFinding(kind="unsupported", evidence_ids=("e1",), severity="high", claim_index=0)
    assert finding.evidence_ids == ("e1",) and finding.claim_index == 0


def test_req_14_ask_planning_goes_to_vault_analyst():
    assert next_step(state(mode="ask", status="planning")) == "vault_analyst"


def test_req_14_ask_researching_goes_to_draft():
    assert next_step(state(mode="ask", status="researching")) == "draft"


def test_req_14_ask_synthesizing_goes_to_fact_auditor():
    assert next_step(state(mode="ask", status="synthesizing")) == "fact_auditor"


def test_req_50_ask_open_high_finding_below_bound_goes_to_vault_analyst():
    assert next_step(state(mode="ask", status="auditing", findings=[HIGH], iteration=1)) == "vault_analyst"


def test_req_50_ask_loop_bound_goes_to_finalize():
    assert next_step(state(mode="ask", status="auditing", findings=[HIGH], iteration=2)) == "vault_analyst"
    bound = state(mode="ask", status="auditing", findings=[HIGH], iteration=3, max_iterations=3)
    assert next_step(bound) == "finalize"


def test_req_14_ask_resolved_or_low_findings_go_to_finalize():
    low = HIGH.model_copy(update={"severity": "low"})
    done = HIGH.model_copy(update={"resolved": True})
    assert next_step(state(mode="ask", status="auditing", findings=[low, done])) == "finalize"
    assert next_step(state(mode="ask", status="auditing")) == "finalize"


def test_req_14_ask_awaiting_human_without_decision_goes_to_human():
    assert next_step(state(mode="ask", status="awaiting_human")) == "human"


def test_req_14_ask_approval_goes_to_writer_and_rejection_to_end():
    assert next_step(state(mode="ask", status="awaiting_human", approved=True)) == "writer"
    assert next_step(state(mode="ask", status="awaiting_human", approved=False)) == "end"


def test_req_14_ask_done_or_error_goes_to_end():
    assert next_step(state(mode="ask", status="done")) == "end"
    assert next_step(state(mode="ask", status="error")) == "end"
