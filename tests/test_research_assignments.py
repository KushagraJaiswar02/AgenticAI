import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from app.browser_observation import select_page_sections
from app.browser_research import Objective, ResearchState, requested_source_count, run_research
from app.errors import LLMProviderError
from app.fake_provider import FakeLLMProvider
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.llm import LLMResponse
from app.orchestrator import Orchestrator
from app.policy import RequestAuthority, active_authority
from app.research_budget import ResearchBudget, ResearchLimits
from app.research_requirements import parse_research_requirements
from app.tools import Tool, ToolExecutionResult, ToolRegistry


AUTHENTICATION, MERN = json.loads(
    (Path(__file__).parent / "data" / "research_assignments.json").read_text(encoding="utf-8")
)


def test_authentication_prompt_requires_three_documentation_pages():
    assert requested_source_count(AUTHENTICATION) == 3


def test_search_does_not_consume_the_only_article_slot():
    article = "https://docs.example/session"
    calls = []

    def execute(name, args):
        calls.append(name)
        if name == "search_web":
            return ToolExecutionResult(True, data={"sources": [{"url": article, "text": "Session"}]})
        if name == "open_url":
            return ToolExecutionResult(True, data={"url": article})
        return ToolExecutionResult(True, data={
            "url": article, "content": "A session requires an expiration policy.",
            "matches": [{"topic": "session", "match": "heading"}],
        })

    run_research(
        "Research session controls.", ResearchBudget(ResearchLimits(pages=1)),
        execute=execute, destination=lambda url: url or None,
        generate=lambda message, _: '{"objectives":[{"topic":"session"}]}' if message.startswith("Research") else "Evidence.",
    )
    assert calls == ["search_web", "open_url", "get_page_content"]


def test_original_authentication_filename_reaches_the_filesystem(tmp_path):
    registry = ToolRegistry(create_filesystem_tools(FilesystemBoundary([tmp_path])))
    agent = Orchestrator(FakeLLMProvider([]), registry)
    state = ResearchState(AUTHENTICATION, [Objective("Session security", status="supported")])
    state.accepted_sources.update({
        ("docs.example", f"/page-{i}"): f"https://docs.example/page-{i}" for i in range(3)
    })
    token = active_authority.set(RequestAuthority(AUTHENTICATION, browser_evidence_seen=True))
    try:
        result = agent._save_research_report(AUTHENTICATION, "Verified body.", state, "fixture", [])
    finally:
        active_authority.reset(token)
    assert "Saved and verified" in result
    assert (tmp_path / "auth-security-test.md").read_bytes() == b"# Research report\n\nVerified body.\n"


@pytest.mark.parametrize(("phrase", "count", "exact"), [
    ("at least 3 sources", 3, False), ("minimum of five distinct pages", 5, False),
    ("three or more official sources", 3, False), ("exactly four sources", 4, True),
    ("at least 3 distinct, relevant official documentation pages", 3, False),
])
def test_explicit_source_count_and_exact_mode(phrase, count, exact):
    req = parse_research_requirements(f"Research session controls using {phrase}.")
    assert (req.sources, req.exact_sources) == (count, exact)


@pytest.mark.parametrize(("clause", "target", "root"), [
    ('Save the findings as "notes here.md" in my workspace, then independently read the file back.', "notes here.md", True),
    ("Save findings as notes.md in the current directory and verify its contents.", "notes.md", False),
    ("Save findings as notes.md. Independently read it back. Do not modify project code.", "notes.md", False),
    ("Save findings as notes.md in C:/unapproved/ and verify it.", None, False),
    ("Save findings as ../notes.md and verify it.", None, False),
    ("Save findings as one.md. Then save the report as two.md.", None, False),
])
def test_report_target_is_bounded_but_allows_followup_instructions(clause, target, root):
    req = parse_research_requirements("Research session controls. " + clause)
    assert req.report_filename == target
    assert req.workspace_root == root


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="allow")


class BrowserFixtureTool(Tool):
    input_model = ToolInput

    def __init__(self, name, execute):
        self.name = name
        self._execute = execute

    def execute(self, arguments):
        return self._execute(self.name, arguments.model_dump())


def test_exact_live_prompts_complete_in_scripted_orchestration(tmp_path):
    for prompt in (AUTHENTICATION, MERN):
        requirements = parse_research_requirements(prompt)
        parsed = [item.name for item in requirements.stages]
        assert parsed == ([] if prompt == AUTHENTICATION else [
            "Authentication", "Inventory", "Checkout and payments", "Order lifecycle", "System architecture",
        ])
        labels = parsed or ["session controls"]
        urls = [f"https://publisher-{number}.example/guide" for number in range(1, 6 if parsed else 4)]
        queries = {label.casefold(): [urls[i]] if parsed else urls for i, label in enumerate(labels)}
        current = ""
        reads = []

        def execute(name, args):
            nonlocal current
            if name == "search_web":
                return ToolExecutionResult(True, data={"sources": [
                    {"url": url, "text": "Reference"} for url in queries[args["query"].casefold()]
                ]})
            if name == "open_url":
                current = args["url"]
                return ToolExecutionResult(True, data={"url": current})
            reads.append(current)
            return ToolExecutionResult(True, data={
                "url": current, "content": f"Synthetic extracted fixture for {current}: {', '.join(args['topics'])}.",
                "matches": [{"topic": topic, "match": "heading"} for topic in args["topics"]],
            })

        if parsed:
            plan = {"stages": [{"name": label, "search_query": label} for label in labels]}
            report = "\n".join(f"## {name}\nFixture finding." + (
                "\n### Race condition: reservation\n### Race condition: stock deduction\n### Payment integrity: repeated callback"
                "\n### Failed notification\n### Fulfillment interruption" if name == "Failure Scenarios" else ""
            ) for name in requirements.sections)
        else:
            plan = {"search_query": labels[0], "objectives": [{"topic": "session"}]}
            report = "Synthetic session research."
        provider = FakeLLMProvider([LLMResponse(text=json.dumps(plan)), LLMResponse(text=report)])
        registry = ToolRegistry([*create_filesystem_tools(FilesystemBoundary([tmp_path])),
            *(BrowserFixtureTool(name, execute) for name in ("search_web", "open_url", "get_page_content"))])
        result = Orchestrator(provider, registry, research_limits=ResearchLimits(iterations=24)).process(prompt)
        assert reads == urls
        assert requirements.report_filename is not None
        target = tmp_path / requirements.report_filename
        if parsed:
            # This fixture contains document excerpts but no grounded failure analysis.
            assert "Partial research findings" in result and "No report was saved" in result
            assert not target.exists()
            continue
        assert "Saved and verified" in result
        assert [row["tool_name"] for row in registry.audit_logger.records][-2:] == ["create_file", "read_file"]
        saved = target.read_text(encoding="utf-8")
        assert all(url in saved for url in urls)
        assert all(f"## {name}" in saved for name in requirements.sections)


@pytest.mark.parametrize("failure", ["search", "navigation", "extraction", "planning"])
def test_independent_stages_survive_isolated_failures(failure):
    prompt = "Research two areas. (1) Alpha: calibration. (2) Beta: retention."
    states = []
    current = ""

    def execute(name, args):
        nonlocal current
        if name == "search_web":
            site = "alpha" if "alpha" in args["query"].casefold() else "beta"
            if site == "alpha" and failure == "search":
                return ToolExecutionResult(False, data={"status": "blocked"})
            return ToolExecutionResult(True, data={"sources": [
                {"url": f"https://{site}.example/reference", "text": "Reference"}
            ]})
        if name == "open_url":
            current = args["url"]
            failed = "alpha" in current and failure == "navigation"
            return ToolExecutionResult(not failed, data={"url": current, "status": "timeout" if failed else "navigated"})
        if "alpha" in current and failure == "extraction":
            return ToolExecutionResult(False, data={"status": "empty"})
        return ToolExecutionResult(True, data={"url": current, "content": f"Fixture excerpt from {current}",
            "matches": [{"topic": topic, "match": "heading"} for topic in args["topics"]]})

    def generate(message, instruction):
        if "search strategies" in instruction:
            if failure == "planning":
                raise LLMProviderError("fixture provider failure")
            return '{"stages":[{"name":"Alpha","search_query":"alpha calibration"},{"name":"Beta","search_query":"beta retention"}]}'
        return "Synthesis."

    result = run_research(prompt, ResearchBudget(ResearchLimits(iterations=24)), execute=execute,
                          generate=generate, destination=lambda url: url or None, on_state=states.append)
    assert states[0].stages[-1].status == "complete"
    assert "https://beta.example/reference" in result
    assert states[0].complete == (failure == "planning")


def test_followup_pass_reuses_partial_state_and_skips_accepted_article():
    states = []
    opened = []
    current = ""
    seen_alpha = False

    def execute(name, args):
        nonlocal current, seen_alpha
        if name == "search_web":
            if "beta" in args["query"].casefold():
                sources = ["https://beta.example/retention"]
                seen_alpha = True
            elif seen_alpha:
                sources = ["https://alpha.example/calibration", "https://second.example/pressure"]
            else:
                sources = ["https://alpha.example/calibration"]
            return ToolExecutionResult(True, data={"sources": [
                {"url": url, "text": url.rsplit("/", 1)[-1]} for url in sources
            ]})
        if name == "open_url":
            current = args["url"]
            opened.append(current)
            return ToolExecutionResult(True, data={"url": current})
        topic = current.rsplit("/", 1)[-1]
        return ToolExecutionResult(True, data={"url": current, "content": f"Fixture for {topic}",
            "matches": [{"topic": topic, "match": "heading"}]})

    run_research("Research the system. (1) Alpha: calibration and pressure. (2) Beta: retention.",
                 ResearchBudget(ResearchLimits(iterations=24, searches=5)), execute=execute,
                 generate=lambda payload, instruction: "{}" if "search strategies" in instruction else "Synthesis.",
                 destination=lambda url: url or None, on_state=states.append)
    assert states[0].complete
    assert len(states[0].stages[0].allowances) == 2
    assert opened.count("https://alpha.example/calibration") == 1


def test_stage_requirements_preserve_global_and_local_source_floors():
    request = parse_research_requirements(
        "Research using three sources per stage and at least seven distinct pages overall. "
        "(1) Beta [after: Alpha]: retention. Use exactly four sources. "
        "(2) Alpha: calibration. Save the report as notes.md in my workspace."
    )
    assert request.sources == 7
    assert [(stage.name, stage.sources, stage.exact_sources, stage.depends_on) for stage in request.stages] == [
        ("Beta", 4, True, ("Alpha",)), ("Alpha", 3, False, ()),
    ]


def test_preferred_publisher_recovery_keeps_count_and_accepts_multiword_body_match():
    states = []
    opened = []
    primary = ["https://first.example/guide", "https://first.example/empty", "https://first.example/missing"]
    alternative = "https://second.example/reference"

    def execute(name, args):
        if name == "search_web":
            urls = primary if args["query"].startswith("site:") else [alternative]
            return ToolExecutionResult(True, data={"sources": [{"url": url, "text": "Cookie attributes"} for url in urls]})
        if name == "open_url":
            opened.append(args["url"])
            return ToolExecutionResult(True, data={"url": args["url"]})
        url = opened[-1]
        usable = url in (primary[0], alternative)
        return ToolExecutionResult(usable, data={"url": url, "content": f"Cookie attributes at {url}",
            "matches": [{"topic": "HttpOnly Secure SameSite cookies", "match": "text"}] if usable else []})

    plan = '{"search_query":"cookie attributes","preferred_host":"first.example","objectives":[{"topic":"HttpOnly Secure SameSite cookies"}]}'
    run_research("Research cookie attributes. Find at least two distinct official documentation pages.",
                 ResearchBudget(ResearchLimits(iterations=24)), execute=execute,
                 generate=lambda _, instruction: plan if instruction.startswith("Plan") else "Synthesis.",
                 destination=lambda url: url or None, on_state=states.append)
    assert states[0].complete
    assert list(states[0].accepted_sources.values()) == [primary[0], alternative]
    assert opened == [*primary, alternative]


def test_dependencies_run_in_order_and_unknown_dependency_stays_blocked():
    prompt = ("Research the system. (1) Gamma [after: Beta]: recovery. "
              "(2) Beta [after: Alpha]: retention. (3) Alpha: calibration. "
              "(4) Delta [after: Unknown]: testing.")
    states = []
    queries = []
    current = ""

    def execute(name, args):
        nonlocal current
        if name == "search_web":
            topic = args["query"].split()[0].casefold()
            queries.append(topic)
            return ToolExecutionResult(True, data={"sources": [{"url": f"https://{topic}.example/guide", "text": topic}]})
        if name == "open_url":
            current = args["url"]
            return ToolExecutionResult(True, data={"url": current})
        return ToolExecutionResult(True, data={"url": current, "content": current,
            "matches": [{"topic": topic, "match": "heading"} for topic in args["topics"]]})

    run_research(prompt, ResearchBudget(ResearchLimits(iterations=24)), execute=execute,
                 generate=lambda *_: "{}", destination=lambda url: url or None, on_state=states.append)
    assert queries == ["alpha", "beta", "gamma"]
    assert [stage.status for stage in states[0].stages] == ["complete", "complete", "complete", "blocked"]


def test_synthesis_provider_failure_preserves_grounded_findings(tmp_path):
    article = "https://docs.example/calibration"

    def execute(name, args):
        if name == "search_web":
            return ToolExecutionResult(True, data={"sources": [{"url": article, "text": "Calibration"}]})
        if name == "open_url":
            return ToolExecutionResult(True, data={"url": article})
        return ToolExecutionResult(True, data={"url": article, "content": "Calibration requires a verified reference sample.",
            "matches": [{"topic": "calibration", "match": "heading"}]})

    registry = ToolRegistry([*create_filesystem_tools(FilesystemBoundary([tmp_path])),
        *(BrowserFixtureTool(name, execute) for name in ("search_web", "open_url", "get_page_content"))])

    class FailingSynthesisProvider(FakeLLMProvider):
        def generate(self, *args, **kwargs):
            if "only the supplied excerpts" in kwargs.get("system_instruction", ""):
                raise LLMProviderError("fixture synthesis failed")
            return super().generate(*args, **kwargs)

    provider = FailingSynthesisProvider([LLMResponse(text='{"search_query":"calibration","objectives":[{"topic":"calibration"}]}')])
    answer = Orchestrator(provider, registry).process("Research calibration. Save the report as notes.md.")
    assert "Calibration requires a verified reference sample." in answer
    assert "Synthesis diagnostics: provider_failure" in answer
    assert "Saved and verified" in answer
    assert (tmp_path / "notes.md").exists()


def test_overlapping_security_heading_does_not_count_as_a_source_match():
    topics = ["Cross-Site Request Forgery Prevention"]
    for heading in ("Cross Site Scripting Prevention", "Server Side Request Forgery Prevention"):
        excerpt, matches, missing, _ = select_page_sections([
            {"heading": [heading], "parts": ["Review controls for this distinct issue."], "level": 1}
        ], topics, 1000, evidence_window=True)
        assert not excerpt and not matches and missing == topics


def test_synthesis_retries_once_with_the_observed_urls():
    from app.browser_research import _finish

    url = "https://docs.example/guide"
    state = ResearchState("Research calibration", [Objective("calibration", status="supported")])
    state.accepted_sources[("docs.example", "/guide")] = url
    state.evidence.append({"url": url, "content": "Calibration evidence."})
    instructions = []

    def generate(_, instruction):
        instructions.append(instruction)
        return "Unsupported URL https://unknown.example/guide" if len(instructions) == 1 else f"Supported finding. {url}"

    assert "Supported finding" in _finish(state, generate)
    assert len(instructions) == 2 and url in instructions[1]
    assert state.synthesis_error is None
