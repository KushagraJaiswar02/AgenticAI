import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from app.browser_observation import select_page_sections
from app.browser_research import Objective, ResearchState, STAGE_PLAN_INSTRUCTION
from app.fake_provider import FakeLLMProvider
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.llm import LLMResponse
from app.orchestrator import Orchestrator
from app.research_budget import ResearchLimits
from app.research_checkpoints import ResearchCheckpoints
from app.research_requirements import parse_research_requirements
from app.research_synthesis import validate_synthesis
from app.tools import Tool, ToolExecutionResult, ToolRegistry


PROMPT = (Path(__file__).parent / "data" / "git_research_assignment.txt").read_text(encoding="utf-8-sig").strip()
DOCS = {
    "status": ["Displays paths that have differences between the index and HEAD and between the working tree and the index."],
    "diff": ["View changes between the working tree and the index.",
             "Use --staged to view changes between the index and the HEAD commit."],
    "log": ["Shows the commit logs for this project."],
}
BASE = "https://git-scm.com/docs/git-"
PLAN = {"stages": [{"name": name, "search_query": key} for name, key in (
    ("Working tree", "status"), ("Reviewing changes", "diff"), ("Commit history", "log"))]}
FACT = DOCS["diff"][0]
PACKET = {"requirements": {"r1": {"topic": "git diff", "status": "supported"}},
          "sources": {"e1": {"url": BASE + "diff", "passages": {"r1": [FACT]}}}}


def _response(citation="e1", quote=FACT):
    return json.dumps({"findings": [{"requirement": "r1", "citation": citation, "quote": quote}]})


@pytest.mark.parametrize(("raw", "code"), [
    (" ", "empty_output"), ("{broken", "malformed_output"), ('{"findings":{}}', "malformed_output"),
    (_response("https://"), "invalid_citation"), (_response("e5"), "uninspected_citation"),
    (_response("https://git-scm.com/docs/git-show"), "uninspected_citation"),
    (_response(quote="The command shows only remote commits."), "unsupported_claim"),
    ('{"findings":[]}', "missing_requirement"),
])
def test_precise_synthesis_rejections(raw, code):
    findings, issues = validate_synthesis(raw, PACKET)
    assert not findings
    assert issues[0].code == code


def test_valid_synthesis_quotes_the_supporting_source():
    assert validate_synthesis(_response(), PACKET) == ({"r1": ("e1", FACT)}, [])


def test_git_subtopics_require_two_distinct_comparisons():
    topics = ["git diff", "git diff --staged"]
    merge = {"heading": ["Combined diff format"], "level": 2,
             "parts": ['It is preceded by a "git diff" header when listing changed files in a merge.']}
    _, matches, missing, _ = select_page_sections([merge], topics, 1000, evidence_window=True)
    assert not matches and missing == topics
    normal = {"heading": ["Description"], "level": 2,
              "blocks": [{"kind": "text", "parts": [DOCS["diff"][0]], "prose": True}]}
    _, matches, missing, _ = select_page_sections([normal], topics, 1000, evidence_window=True)
    assert [row["topic"] for row in matches] == ["git diff"]
    assert missing == ["git diff --staged"]


@pytest.mark.parametrize("text", [
    "Show changes between the working tree and the index or a tree, or changes between two trees.",
    "This form compares paths. You can omit the --no-index option when running in a working tree controlled by Git.",
])
def test_git_diff_alternative_modes_do_not_verify_the_bare_command(text):
    overview = {"heading": ["Description"], "level": 2, "parts": [text]}
    _, matches, missing, _ = select_page_sections([overview], ["git diff"], 1000, evidence_window=True)
    assert not matches and missing == ["git diff"]


def test_related_heading_without_substantive_support_does_not_complete_requirement():
    objective = Objective("payment signature verification")
    state = ResearchState("Research payment signature verification.", [objective], strict_coverage=True)
    text = "Payment signature verification\nThis page lists resources for payments and customer support."
    state.add_evidence({"url": "https://docs.example/guide", "content": text, "matches": [{
        "topic": objective.topic, "heading": "Payment signature verification", "match": "heading", "start": 0, "end": len(text),
    }]}, [objective])
    assert objective.status == "partial"
    assert not state.complete and not state.accepted_sources


class BrowserArgs(BaseModel):
    model_config = ConfigDict(extra="allow")


class BrowserTool(Tool):
    input_model = BrowserArgs

    def __init__(self, name, execute):
        self.name = name
        self._execute = execute

    def execute(self, arguments):
        return self._execute(self.name, arguments.model_dump())


class ReportProvider(FakeLLMProvider):
    def __init__(self, replies=()):
        super().__init__([])
        self.replies = iter(replies)
        self.synthesis = []

    def generate(self, prompt, *args, system_instruction=None, **kwargs):
        if system_instruction == STAGE_PLAN_INSTRUCTION:
            return LLMResponse(text=json.dumps(PLAN))
        packet = json.loads(prompt)
        self.synthesis.append((packet, system_instruction))
        answer = next(self.replies, None)
        if isinstance(answer, BaseException):
            raise answer
        if answer is None:
            answer = json.dumps({"findings": [
                {"requirement": req, "citation": source, "quote": passages[0]}
                for source, item in packet["sources"].items()
                for req, passages in item["passages"].items()
            ]})
        return LLMResponse(text=answer)


def _agent(tmp_path, provider, calls, *, incomplete=False, checkpoints=None, mismatch=False):
    current = ""

    def execute(name, args):
        nonlocal current
        calls.append(name)
        if name == "search_web":
            query = args["query"].casefold()
            topic = next((key for key in DOCS if key in query), "diff")
            return ToolExecutionResult(True, data={"sources": [{"url": BASE + topic, "text": "git " + topic}]})
        if name == "open_url":
            current = args["url"]
            return ToolExecutionResult(True, data={"url": current})
        key = current.rsplit("-", 1)[-1]
        lines = DOCS[key][:1] if incomplete and key == "diff" else DOCS[key]
        sections = [{"heading": ["Description"], "level": 2,
                     "blocks": [{"kind": "text", "parts": [line], "prose": True} for line in lines]}]
        content, matches, _, _ = select_page_sections(sections, args["topics"], args["max_chars"], evidence_window=True)
        return ToolExecutionResult(True, data={"url": current, "content": content, "matches": matches})

    files = create_filesystem_tools(FilesystemBoundary([tmp_path]))
    if mismatch:
        read_file = next(tool for tool in files if tool.name == "read_file")
        read_file._execute_read = lambda args, **_: ToolExecutionResult(
            True, data={"path": args.path, "content": "Content was changed before readback."}
        )
    registry = ToolRegistry([*files, *(BrowserTool(n, execute) for n in ("search_web", "open_url", "get_page_content"))])
    return Orchestrator(provider, registry, research_limits=ResearchLimits(iterations=24), research_checkpoints=checkpoints), registry


@pytest.mark.parametrize("first", ["", "malformed", _response("e99")])
def test_exact_git_assignment_retries_synthesis_without_reopening_sources(tmp_path, first):
    provider, calls = ReportProvider([first]), []
    agent, registry = _agent(tmp_path, provider, calls)
    result = agent.process(PROMPT)
    assert calls == ["search_web", "open_url", "get_page_content"] * 3
    assert len(provider.synthesis) == 2
    packet, _ = provider.synthesis[0]
    assert packet["user_request"] == PROMPT and packet == provider.synthesis[1][0]
    assert [row["topic"] for row in packet["requirements"].values()].count("git diff --staged") == 1
    assert parse_research_requirements(PROMPT).sections[-1] == "Source Register"
    assert "Saved and verified" in result
    assert [record["tool_name"] for record in registry.audit_logger.records][-2:] == ["create_file", "read_file"]
    report = (tmp_path / "jarvis-git-research-test.md").read_text(encoding="utf-8")
    assert "## Source Register" in report and "Both can show changes to the same file" in report


def test_partial_git_assignment_reports_uncovered_option_and_withholds_final_file(tmp_path):
    provider, calls = ReportProvider(), []
    agent, _ = _agent(tmp_path, provider, calls, incomplete=True)
    result = agent.process(PROMPT)
    assert "Partial research findings" in result and "git diff --staged**: no qualifying evidence" in result
    assert "Shows the commit logs for this project." in result
    assert "No report was saved" in result
    assert not (tmp_path / "jarvis-git-research-test.md").exists()


def test_explicit_partial_report_is_saved_and_independently_read(tmp_path):
    prompt = PROMPT.replace("Save the completed findings", "Save the partial report").replace(
        "If requirements remain unmet, return the partial findings and withhold the final report.", ""
    ).strip()
    agent, registry = _agent(tmp_path, ReportProvider(), [], incomplete=True)
    result = agent.process(prompt)
    assert "Saved and verified the partial report" in result
    assert (tmp_path / "jarvis-git-research-test.md").read_text(encoding="utf-8").startswith("# Research report\n\n# Partial")
    assert [record["tool_name"] for record in registry.audit_logger.records][-2:] == ["create_file", "read_file"]


def test_checkpoint_recovers_after_interrupted_synthesis_without_browser(tmp_path):
    path = tmp_path / "state" / "evidence.db"
    first, calls = _agent(tmp_path, ReportProvider([KeyboardInterrupt()]), [], checkpoints=ResearchCheckpoints(path))
    with pytest.raises(KeyboardInterrupt):
        first.process(PROMPT)
    assert path.is_file()
    key = ResearchCheckpoints.key(PROMPT, str(tmp_path), str(tmp_path))
    assert ResearchCheckpoints(path).load(key)["accepted"]
    second_calls = []
    second, _ = _agent(tmp_path, ReportProvider(), second_calls, checkpoints=ResearchCheckpoints(path))
    assert "Saved and verified" in second.process(PROMPT)
    assert second_calls == []
    assert ResearchCheckpoints(path).load(key) is None


def test_file_mismatch_never_confirms_verification(tmp_path):
    agent, registry = _agent(tmp_path, ReportProvider(), [], mismatch=True)
    result = agent.process(PROMPT)
    assert "could not verify the contents" in result
    assert "Saved and verified" not in result
    assert [record["tool_name"] for record in registry.audit_logger.records][-2:] == ["create_file", "read_file"]
