import json

import pytest

from app import metrics
from app.answer_depth import AnswerDepth, Completion, InvestigationDepth, TaskCategory, assess_task, materialized_stages
from app.browser_research import Objective, ResearchState, allocate_stage, is_research_request, _git_manual_rank
from app.fake_provider import FakeLLMProvider
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.research_budget import ResearchBudget, ResearchLimits, ResearchLimitReached
from app.research_support import assess_passage, opposing_claims
from app.research_synthesis import _analysis_rows, validate_synthesis
from app.tools import ToolRegistry


@pytest.mark.parametrize(("prompt", "category", "depth"), [
    ("What is MongoDB indexing?", TaskCategory.CONCEPT, AnswerDepth.EXPLANATORY),
    ("What is a JWT?", TaskCategory.CONCEPT, AnswerDepth.EXPLANATORY),
    ("What does HTTP 401 mean?", TaskCategory.FACT, AnswerDepth.DIRECT),
    ("Explain MongoDB compound indexes and their trade-offs.", TaskCategory.COMPARISON, AnswerDepth.DETAILED),
    ("Compare session-based authentication and JWT authentication.", TaskCategory.COMPARISON, AnswerDepth.DETAILED),
    ("Explain how payment webhooks work.", TaskCategory.TECHNICAL, AnswerDepth.DETAILED),
])
def test_explanations_do_not_require_browser_work(prompt, category, depth):
    task = assess_task(prompt)
    assert task.category == category and task.depth == depth
    assert task.investigation == InvestigationDepth.NONE
    assert not is_research_request(prompt)


@pytest.mark.parametrize(("prompt", "depth"), [
    ("Answer in one sentence. Explain why indexing helps.", AnswerDepth.DIRECT),
    ("Explain briefly how compound indexes work.", AnswerDepth.DIRECT),
    ("Give me a detailed explanation of document indexes.", AnswerDepth.DETAILED),
    ("Perform comprehensive research on indexing.", AnswerDepth.COMPREHENSIVE),
    ("Give me a comprehensive explanation of B-trees.", AnswerDepth.COMPREHENSIVE),
])
def test_explicit_depth_and_separate_investigation(prompt, depth):
    task = assess_task(prompt)
    assert task.depth == depth
    assert (task.investigation == InvestigationDepth.STRUCTURED) == ("research" in prompt)
    if "one sentence" in prompt:
        assert task.answer_format == "one sentence"


def test_brief_high_stakes_design_retains_dependencies_and_evidence_requirements():
    prompt = "Design a reliable MERN e-commerce checkout system. Explain briefly. Only give me the final answer."
    task = assess_task(prompt)
    assert task.category == TaskCategory.MULTI_STAGE and task.depth == AnswerDepth.DIRECT
    assert task.investigation == InvestigationDepth.STRUCTURED and task.web and task.reserve_finalization
    assert task.evidence_requirements and "final answer only" in task.constraints
    assert {item.name for item in materialized_stages(task)} == {"Inventory", "Payments", "Order lifecycle", "System design"}
    assert materialized_stages(task)[-1].depends_on == ("Inventory", "Payments")


def test_audit_coding_debugging_and_artifact_categories():
    audit = assess_task("Audit a full-stack project's authentication and payment implementation.")
    assert audit.category == TaskCategory.AUDIT and not audit.web
    assert audit.investigation == InvestigationDepth.STRUCTURED and "read_file" in audit.tools
    assert assess_task("Implement validation for the calendar form.").category == TaskCategory.IMPLEMENTATION
    assert assess_task("Troubleshoot this checkout error.").category == TaskCategory.TROUBLESHOOTING
    artifact = assess_task("Create a file named summary.md and verify it.")
    assert artifact.category == TaskCategory.ARTIFACT and "independent readback" in artifact.verification


def test_orchestrator_applies_depth_without_issuing_tools_for_a_known_explanation(monkeypatch):
    captured = []
    records = []

    class Provider(FakeLLMProvider):
        def generate(self, prompt, tools=None, *, system_instruction=None):
            captured.append((prompt, tools, system_instruction))
            return LLMResponse(text="HTTP 401 means the request lacks valid authentication credentials.")

    monkeypatch.setattr(metrics, "write", records.append)
    assert Orchestrator(Provider([])).process("What does HTTP 401 mean? Answer in one sentence.").startswith("HTTP 401")
    assert captured[0][1] == [] and "one sentence" in captured[0][2]
    task = next(record for record in records if record["type"] == "task")
    assert task["tool_call_count"] == 0 and task["completion"]["outcome"] == Completion.COMPLETE


def test_stage_allocation_preserves_later_inspection_and_weights_extra_work(monkeypatch):
    assert allocate_stage(7, 3, [20, 2, 1]) == 3
    assert allocate_stage(10, 1, [6, 1, 1]) > allocate_stage(10, 1, [1, 6, 1])
    monkeypatch.setattr("app.research_budget.monotonic", lambda: 10)
    budget = ResearchBudget(ResearchLimits(seconds=20))
    budget.collection_deadline = 24
    monkeypatch.setattr("app.research_budget.monotonic", lambda: 25)
    with pytest.raises(ResearchLimitReached, match="reserved for synthesis"):
        budget.reserve_search()
    budget.collection_deadline = None
    budget.reserve_provider()


def test_unversioned_git_manual_precedes_versions_and_unrequested_locales():
    objectives = [Objective("git diff"), Objective("git diff --staged")]
    urls = ["https://git-scm.com/docs/git-diff", "https://git-scm.com/docs/git-diff/2.21.0.html",
            "https://git-scm.com/docs/git-diff/es.html"]
    assert [_git_manual_rank(url, objectives) for url in urls] == [2, 1, 0]


@pytest.mark.parametrize(("topic", "text", "url"), [
    ("CSRF protection", "HttpOnly protects the cookie, but an XSS attack combined with a CSRF attack still sends the cookie.", "https://cheatsheetseries.owasp.org/controls"),
    ("stock reservation", "MongoDB guarantees atomic updates to individual documents.", "https://www.mongodb.com/docs/manual/core/write-operations-atomicity"),
    ("reservation expiry", "MongoDB guarantees atomic updates to individual documents.", "https://www.mongodb.com/docs/manual/core/write-operations-atomicity"),
    ("signature verification", "Debug metadata in the Stripe-Signature header helps diagnose problems before verification.", "https://docs.stripe.com/events/manage-webhook-endpoints"),
])
def test_related_text_never_passes_as_direct_support(topic, text, url):
    assert assess_passage(topic, text, url).support == "context"
    objective = Objective(topic)
    state = ResearchState("Research the topic.", [objective], strict_coverage=True)
    state.add_evidence({"url": url, "content": text, "matches": [
        {"topic": topic, "match": "text", "start": 0, "end": len(text)}
    ]}, [objective])
    assert objective.status == "partial" and not state.complete


def test_quality_distinguishes_primary_secondary_clipped_and_conflicting_evidence():
    text = "Validate a CSRF token before accepting the request to prevent CSRF."
    primary = assess_passage("CSRF protection", text, "https://cheatsheetseries.owasp.org/example")
    assert primary.support == "direct" and primary.complete and primary.source_type == "primary documentation"
    assert assess_passage("CSRF protection", text, "https://dev.to/author/article").support == "context"
    assert not assess_passage("CSRF protection", text, "https://cheatsheetseries.owasp.org/example", clipped=True).complete
    assert opposing_claims("Clients must retain the reference.", "Clients must not retain the reference.")


def test_generic_passage_cannot_automatically_complete_unrelated_objectives():
    objectives = [Objective("index storage"), Objective("webhook routing")]
    state = ResearchState("Research both topics.", objectives, strict_coverage=True)
    text = "Index storage and webhook routing require persistent configuration across a service restart."
    state.add_evidence({"url": "https://docs.example/guide", "content": text, "matches": [
        {"topic": item.topic, "match": "text", "start": 0, "end": len(text)} for item in objectives
    ]}, objectives)
    assert [item.status for item in objectives] == ["supported", "partial"]


def test_source_id_selects_exact_passage_and_analysis_requires_independent_premises():
    packet = {"requirements": {"r1": {"topic": "inventory", "status": "supported"},
                               "r2": {"topic": "atomic updates", "status": "supported"}},
              "sources": {"e1": {"url": "https://www.mongodb.com/docs/reference",
                                 "passages": {"r1": ["Inventory quantities describe units currently available."],
                                              "r2": ["Atomic updates apply to individual documents."]}}},
              "deliverable": {"sections": ["Proposed Architecture"], "failure_scenarios": 0, "integrity_scenarios": 0},
              "stages": []}
    rows = [{"requirement": key, "citation": "e1", "passage": 1} for key in ("r1", "r2")]
    analysis = {"kind": "architecture", "title": "Inventory update workflow", "premises": ["r1", "r2"],
                "reasoning": "Use atomic updates to keep inventory document changes together.",
                "assumption": "The design assumes one document per stock item."}
    answer = json.dumps({"findings": rows, "analysis": [analysis]})
    findings, issues = validate_synthesis(answer, packet)
    assert len(findings) == 2 and not issues
    valid, issues = _analysis_rows(answer, packet, findings)
    assert len(valid) == 1 and not issues
    invalid = json.dumps({"findings": rows, "analysis": [{**analysis, "premises": ["r1", "r9"]}]})
    valid, issues = _analysis_rows(invalid, packet, findings)
    assert not valid and issues[0].code == "unsupported_analysis"
    packet["sources"]["e1"]["passages"]["r1"].append("Inventory quantities describe units currently")
    clipped = json.dumps({"findings": [{"requirement": "r1", "citation": "e1", "passage": 2}]})
    findings, issues = validate_synthesis(clipped, packet)
    assert not findings and issues[0].code == "unsupported_claim"


def test_general_artifact_completion_requires_actual_independent_readback(tmp_path, monkeypatch):
    records = []
    monkeypatch.setattr(metrics, "write", records.append)
    registry = ToolRegistry(create_filesystem_tools(FilesystemBoundary([tmp_path])))
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall("create_file", {"path": "notes.md", "content": "Verified content."})),
                                LLMResponse(text="The file was created.")])
    Orchestrator(provider, registry).process("Create a file named notes.md and verify the saved contents.")
    assert (tmp_path / "notes.md").read_text() == "Verified content."
    assert [row["tool_name"] for row in registry.audit_logger.records][-2:] == ["create_file", "read_file"]
    task = next(record for record in records if record["type"] == "task")
    assert task["completion"] == {"outcome": Completion.COMPLETE.value, "unmet": []}


def test_generated_claim_of_save_is_not_completion_without_tools(monkeypatch):
    rows = []
    monkeypatch.setattr(metrics, "write", rows.append)
    Orchestrator(FakeLLMProvider([LLMResponse(text="Saved and verified.")])).process("Create a file named notes.md and verify it.")
    task = next(row for row in rows if row["type"] == "task")
    assert task["completion"]["outcome"] != Completion.COMPLETE and "requested artifact" in task["completion"]["unmet"]


def test_project_audit_uses_existing_local_filesystem_path(tmp_path, monkeypatch):
    (tmp_path / "authentication.txt").write_text("Fixture describes session handling.", encoding="utf-8")
    (tmp_path / "payments.txt").write_text("Fixture describes a test payment flow.", encoding="utf-8")
    records = []
    monkeypatch.setattr(metrics, "write", records.append)
    registry = ToolRegistry(create_filesystem_tools(FilesystemBoundary([tmp_path])))
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("read_file", {"path": "authentication.txt"})),
        LLMResponse(tool_call=ToolCall("read_file", {"path": "payments.txt"})),
        LLMResponse(text="The inspected files describe session handling and a test payment flow."),
    ])
    result = Orchestrator(provider, registry).process("Audit this project's authentication and payment implementation.")
    observed = [row["tool_name"] for row in registry.audit_logger.records]
    assert observed == ["read_file", "read_file"]
    task = next(row for row in records if row["type"] == "task")
    assert task["assessment"]["investigation"] == InvestigationDepth.STRUCTURED.value
    assert "inspected files" in result and task["completion"]["outcome"] == Completion.COMPLETE.value
