"""Turn-level requirements shared by routing, research, synthesis and completion."""

from dataclasses import dataclass
from enum import StrEnum
import re

from app.research_requirements import ResearchRequirements, StageRequirement, parse_research_requirements


class AnswerDepth(StrEnum):
    DIRECT = "DIRECT"
    EXPLANATORY = "EXPLANATORY"
    DETAILED = "DETAILED"
    COMPREHENSIVE = "COMPREHENSIVE"


class InvestigationDepth(StrEnum):
    NONE = "NONE"
    FOCUSED = "FOCUSED"
    STRUCTURED = "STRUCTURED"


class TaskCategory(StrEnum):
    FACT = "factual"
    CONCEPT = "conceptual"
    TECHNICAL = "technical_explanation"
    COMPARISON = "comparison"
    IMPLEMENTATION = "implementation"
    TROUBLESHOOTING = "troubleshooting"
    AUDIT = "project_audit"
    RESEARCH = "research"
    MULTI_STAGE = "multi_stage"
    ARTIFACT = "artifact"


class Completion(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIALLY_COMPLETE = "PARTIALLY_COMPLETE"
    INCOMPLETE = "INCOMPLETE"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class InvestigationScope:
    name: str
    topics: tuple[str, ...]
    depends_on: tuple[str, ...] = ()
    minimum_sources: int = 1

    @property
    def effort(self) -> int:
        return 2 + len(self.topics) + self.minimum_sources


@dataclass(frozen=True)
class TaskAssessment:
    category: TaskCategory
    outcome: str
    depth: AnswerDepth
    investigation: InvestigationDepth
    answer_format: str
    scopes: tuple[InvestigationScope, ...]
    investigation_requirements: tuple[str, ...]
    evidence_requirements: tuple[str, ...]
    tools: tuple[str, ...]
    verification: tuple[str, ...]
    completion_criteria: tuple[str, ...]
    constraints: tuple[str, ...]
    complexity: int
    research: ResearchRequirements
    inferred_stages: bool = False

    @property
    def web(self) -> bool:
        return "search_web" in self.tools

    @property
    def reserve_finalization(self) -> bool:
        return self.web and (self.investigation == InvestigationDepth.STRUCTURED or self.research.save_requested)

    @property
    def explanatory_only(self) -> bool:
        return self.investigation == InvestigationDepth.NONE

    def response_instruction(self) -> str:
        detail = {
            AnswerDepth.DIRECT: "Answer directly with the essential fact or result.",
            AnswerDepth.EXPLANATORY: "Explain the concept and add an example only if useful.",
            AnswerDepth.DETAILED: "Structure the requested reasoning, relevant examples and trade-offs.",
            AnswerDepth.COMPREHENSIVE: "Cover independent requirements, dependencies, trade-offs and limitations.",
        }[self.depth]
        instructions = [detail, self.outcome + "."]
        if self.answer_format == "one sentence":
            instructions.append("Use one sentence for the final answer unless essential correctness requires more.")
        if "final answer only" in self.constraints:
            instructions.append("Give the final answer without process narration.")
        if self.explanatory_only:
            instructions.append("Use available knowledge. Do not start research or use tools for this explanation.")
        else:
            instructions.append("Distinguish observed results from assumptions. Do not claim a tool action without a successful result.")
            if "inspect workspace" in self.investigation_requirements:
                instructions.append("Inspect the relevant local files before drawing conclusions. Use the existing filesystem tools and respect the user's scope.")
            if "independent readback" in self.verification:
                instructions.append("Verify the finished artifact through a separate read before claiming verification.")
        return " ".join(instructions)

    def planning_summary(self) -> dict:
        return { "answer_depth": self.depth.value, "investigation_depth": self.investigation.value,
                 "answer_format": self.answer_format, "evidence_standards": self.evidence_requirements,
                 "expected_outcome": self.outcome, "verification": self.verification,
                 "stage_effort": {scope.name: scope.effort for scope in self.scopes} }

    def outcome_for(self, *, useful: bool, missing: tuple[str, ...] = (), blocked: bool = False) -> Completion:
        if not missing and useful and not blocked:
            return Completion.COMPLETE
        if useful:
            return Completion.PARTIALLY_COMPLETE
        return Completion.BLOCKED if blocked else Completion.INCOMPLETE


BRIEF = re.compile(r"\b(?:briefly|brief answer|keep (?:it|the answer) (?:brief|short)|one sentence|be concise)\b", re.I)
COMPREHENSIVE = re.compile(r"\b(?:comprehensive|thorough|in.depth)\b", re.I)
DETAILED = re.compile(r"\b(?:detail(?:ed)?|trade[ -]?offs?|examples?)\b", re.I)
LOCAL_AUDIT = re.compile(r"\b(?:audit|review|inspect)\b.{0,100}\b(?:codebase|repo(?:sitory)?|project|implementation)\b", re.I)
IMPLEMENT = re.compile(r"^(?:please\s+)?(?:implement|code|build|add|refactor|patch|fix)\b", re.I)
DESIGN = re.compile(r"\bdesign\b.{0,85}\b(?:architecture|strategy|checkout|payment system)\b", re.I)
STAKES = re.compile(r"\b(?:production|high.traffic|checkout|payments?|security|authenticate|authentication|medical|legal|financial)\b", re.I)
CURRENT = re.compile(r"\b(?:latest|up.to.date|as of today|current version|search the web|look (?:it |this )?up)\b", re.I)
FILE_ACTION = re.compile(r"\b(?:create|save|write|generate)\b.{0,95}\b(?:report|document|markdown|spreadsheet|presentation|file|[\w-]+\.\w+)\b", re.I)
TOOL_CONTEXT = re.compile(r"\b(?:workspace|my files?|this folder|current (?:directory|time|date)|weather|what time is it|today's date|local (?:project|file)|screenshot)\b", re.I)


def web_investigation_requested(prompt: str) -> bool:
    if LOCAL_AUDIT.search(prompt) or IMPLEMENT.match(prompt):
        return False
    return bool(re.search(r"\b(?:perform|conduct|comprehensive)\s+(?:\w+\s+){0,2}research\b", prompt, re.I)
                or (DESIGN.search(prompt) and STAKES.search(prompt)) or CURRENT.search(prompt))


def _inferred_scopes(prompt: str) -> tuple[InvestigationScope, ...]:
    if not DESIGN.search(prompt):
        return ()
    if re.search(r"\bindex(?:es|ing)?\b", prompt, re.I):
        return (InvestigationScope("Workload", ("query patterns", "index selectivity")),
                InvestigationScope("Index selection", ("compound indexes", "query plans"), ("Workload",)),
                InvestigationScope("Operational trade-offs", ("write performance", "index storage", "scaling")))
    if re.search(r"\b(?:checkout|payments?)\b", prompt, re.I):
        return (InvestigationScope("Inventory", ("stock reservation", "reservation expiry", "atomic updates")),
                InvestigationScope("Payments", ("payment initiation", "idempotency", "signature verification")),
                InvestigationScope("Order lifecycle", ("order state transitions", "reconciliation")),
                InvestigationScope("System design", ("checkout workflow", "failure recovery"), ("Inventory", "Payments")))
    return ()


def assess_task(prompt: str, *, web: bool = False) -> TaskAssessment:
    research = parse_research_requirements(prompt)
    text = " ".join(prompt.split())
    audit = bool(LOCAL_AUDIT.search(text))
    web = (web or web_investigation_requested(text)) and not audit
    scopes = tuple(InvestigationScope(stage.name, stage.topics, stage.depends_on, stage.sources)
                   for stage in research.stages)
    inferred = not scopes and web and bool(DESIGN.search(text))
    if inferred:
        scopes = _inferred_scopes(text)
    if audit and not scopes:
        concepts = tuple(match.group() for match in re.finditer(r"\b(?:authentication|payments?|authorization|data flows?|configuration|tests?)\b", text, re.I))
        scopes = (InvestigationScope("Project scope", concepts or ("entry points", "implementation", "verification")),)

    complex_request = bool(scopes or COMPREHENSIVE.search(text) or (DESIGN.search(text) and STAKES.search(text)))
    if audit:
        category = TaskCategory.AUDIT
    elif web:
        category = TaskCategory.MULTI_STAGE if complex_request else TaskCategory.RESEARCH
    elif FILE_ACTION.search(text):
        category = TaskCategory.ARTIFACT
    elif re.search(r"\b(?:debug|troubleshoot|error|traceback|broken|why.{1,45}(?:fail|doesn't|won't))\b", text, re.I):
        category = TaskCategory.TROUBLESHOOTING
    elif IMPLEMENT.match(text):
        category = TaskCategory.IMPLEMENTATION
    elif re.search(r"\b(?:compare|versus|trade[ -]?offs?|differences? between|evaluate)\b", text, re.I):
        category = TaskCategory.COMPARISON
    elif re.match(r"(?i)^what (?:is|does) (?:http )?\d{3}\b", text):
        category = TaskCategory.FACT
    elif re.match(r"(?i)^(?:what (?:is|are)|define)\b", text):
        category = TaskCategory.CONCEPT
    else:
        category = TaskCategory.TECHNICAL if re.search(r"\b(?:explain|describe|how|why)\b", text, re.I) else TaskCategory.FACT

    artifact = research.save_requested or category == TaskCategory.ARTIFACT
    disk_artifact = research.save_requested or artifact and bool(re.search(
        r"\b(?:save|create (?:a |the )?file|write (?:it |the \w+ )?to|in (?:my |the )?workspace)\b|\b[\w-]+\.(?:md|txt|csv|json|pdf|docx|xlsx)\b", text, re.I
    ))
    local = category in {TaskCategory.AUDIT, TaskCategory.IMPLEMENTATION, TaskCategory.TROUBLESHOOTING}
    use_tools = web or artifact or local or bool(TOOL_CONTEXT.search(text)) or bool(re.match(
        r"^(?:please\s+)?(?:open|read|find|list|launch|play|pause|show|calculate|delete|rename|move|copy|switch|go|change)\b", text, re.I
    ))
    investigation = (InvestigationDepth.STRUCTURED if audit or (web or local) and complex_request
                     else InvestigationDepth.FOCUSED if use_tools else InvestigationDepth.NONE)
    depth = (AnswerDepth.COMPREHENSIVE if complex_request or audit else
             AnswerDepth.DETAILED if DETAILED.search(text) or category == TaskCategory.COMPARISON
             or (category == TaskCategory.TECHNICAL and STAKES.search(text)) else
             AnswerDepth.DIRECT if category == TaskCategory.FACT else AnswerDepth.EXPLANATORY)
    if BRIEF.search(text):
        depth = AnswerDepth.DIRECT
    if re.search(r"\b(?:give|provide|show) (?:me )?(?:only )?the final answer\b|\bonly (?:give|show|provide) (?:me )?the final answer\b", text, re.I):
        final_only = True
    else:
        final_only = False
    answer_format = "one sentence" if re.search(r"\bone sentence\b", text, re.I) else "markdown report" if artifact else "structured answer" if depth in {AnswerDepth.DETAILED, AnswerDepth.COMPREHENSIVE} else "answer"
    constraints = tuple(item for enabled, item in (
        (bool(BRIEF.search(text)), "brief final response"), (final_only, "final answer only"),
        (bool(re.search(r"\bdo not (?:modify|change|write|delete)\b", text, re.I)), "respect requested write restrictions"),
        (bool(re.search(r"\b(?:verify|read (?:it|the file) back)\b", text, re.I)), "explicit verification"),
    ) if enabled)
    evidence = ("inspected passages that establish each requirement", "prefer primary documentation or standards") if web else (
        ("local file observations", "actual tool or test outcomes") if local else ())
    if STAKES.search(text) and web:
        evidence += ("separate direct support from recommendations and assumptions",)
    investigation_requirements = (("discover and inspect relevant sources", "check unresolved requirements") if web else
                                  ("inspect workspace", "gather relevant observations") if local else ())
    tools = (("search_web", "open_url", "get_page_content") if web else ("list_directory", "read_file") if local else ())
    if disk_artifact:
        tools += ("create_file", "read_file")
    verification = (("claim support and requirement coverage",) if web else ("observed results",) if local else ())
    if disk_artifact:
        verification += ("independent readback",)
    criteria = ("answer the original request",) + (("cover major requirements and report gaps",) if use_tools or scopes else ()) + verification
    if re.search(r"\b(?:trade[ -]?offs?|pros and cons)\b", text, re.I):
        criteria += ("explain trade-offs",)
    if re.search(r"\b(?:run (?:the )?tests|run (?:the )?test suite)\b", text, re.I):
        criteria += ("execute requested tests",)
    outcome = "Deliver a verified artifact" if artifact else "Report an evidence-backed investigation" if web or audit else (
        "Resolve or explain the reported issue" if category == TaskCategory.TROUBLESHOOTING else "Answer the user's question or requested action")
    return TaskAssessment(category, outcome, depth, investigation, answer_format, scopes, investigation_requirements,
                          evidence, tools, verification, criteria, constraints, sum(scope.effort for scope in scopes) or (3 if use_tools else 1),
                          research, inferred and bool(scopes))


def materialized_stages(assessment: TaskAssessment) -> tuple[StageRequirement, ...]:
    if not assessment.inferred_stages:
        return assessment.research.stages
    return tuple(StageRequirement(stage.name, ", ".join(stage.topics), stage.topics, stage.minimum_sources, stage.depends_on)
                 for stage in assessment.scopes)
