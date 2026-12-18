"""Parse explicit requirements before a research model is called."""

from dataclasses import dataclass
import re


NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
           "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
           "eighteen", "nineteen", "twenty")
AMOUNT = rf"(?:[1-9]\d{{0,2}}|{'|'.join(NUMBERS)})"
SOURCE = re.compile(
    rf"\b(?P<exact>exactly\s+)?(?P<count>{AMOUNT})\s+(?:or\s+more\s+)?"
    r"(?:(?:credible|independent|relevant|official|primary|written|distinct|different|documentation|technical),?\s+)*"
    r"(?:sources?|articles?|pages?|references?)\b(?P<per_stage>\s+(?:per|for\s+each)\s+(?:stage|area|topic))?",
    re.I,
)
ACTION = r"(?:^|[.!?;]\s+|\b(?:and|then)\s+)(?:save|write|create)\s+"
BENIGN_PREFIX = r"(?:(?!(?:from|of|for)\s+)[a-z][a-z-]*\s+){0,12}(?:(?:as|to|named|called)\s+)?"
REPORT = re.compile(
    ACTION + BENIGN_PREFIX
    + r"""(?:"([a-z0-9][a-z0-9 _.-]{0,99}\.md)"|'([a-z0-9][a-z0-9 _.-]{0,99}\.md)'|([a-z0-9][a-z0-9_.-]{0,99}\.md))"""
    + r"(?:\s+(?:in|to|under)\s+(?:the\s+|my\s+)?(current\s+workspace(?:\s+(?:folder|directory))?|workspace(?:\s+(?:folder|directory))?|current\s+(?:folder|directory)))?"
    + r"(?=\s*(?:$|[.!?;](?![\w/\\])|,\s*(?:then|and)\b|(?:and|then)\s+(?:(?:independently\s+)?(?:read|verify|check))\b))",
    re.I,
)
SAVE_REQUEST = re.compile(ACTION + r"[^.!?;]{0,100}\b(?:findings|report|file|workspace)\b", re.I)
STAGE_HEADING = re.compile(
    r"(?:^|[\s.;])\((\d{1,2})\)\s*([\w/& -]{2,72}?)(?:\s*\[after:\s*([^\]]+)\])?\s*:",
    re.I,
)
GLOBAL_TAIL = re.compile(
    r"[.!?]\s+(?=Use relevant|For each (?:major )?(?:area|stage|topic)|Do not rely|Compare conflicting|Build a coherent"
    r"|Save\b|Write\b|Do not modify\b|Organize\b|Independently read\b)", re.I,
)
MAX_STAGES = 8


def _number(value: str) -> int:
    return int(value) if value.isdecimal() else NUMBERS.index(value.casefold()) + 1


@dataclass(frozen=True)
class StageRequirement:
    name: str
    scope: str
    topics: tuple[str, ...]
    sources: int
    depends_on: tuple[str, ...]
    exact_sources: bool = False


@dataclass(frozen=True)
class ResearchRequirements:
    sources: int = 1
    exact_sources: bool = False
    publishers: int = 1
    save_requested: bool = False
    report_filename: str | None = None
    workspace_root: bool = False
    stages: tuple[StageRequirement, ...] = ()
    omitted_stages: int = 0
    sections: tuple[str, ...] = ()
    failure_scenarios: int = 0
    integrity_scenarios: int = 0
    save_partial: bool = False


def parse_research_requirements(prompt: str) -> ResearchRequirements:
    headings = list(STAGE_HEADING.finditer(prompt))
    spans = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(prompt)
        scope = prompt[heading.end():end]
        if index + 1 == len(headings):
            scope = GLOBAL_TAIL.split(scope, maxsplit=1)[0]
        spans.append((heading.end(), heading.end() + len(scope), scope.strip()))
    global_counts = [
        item for item in SOURCE.finditer(prompt)
        if not any(start <= item.start() < end for start, end, _ in spans)
    ]
    counts = [item for item in global_counts if not item["per_stage"]]
    requested = max(counts, key=lambda item: (_number(item["count"]), bool(item["exact"])), default=None)
    stage_floor = max((_number(item["count"]) for item in global_counts if item["per_stage"]), default=1)
    stages = []
    for heading, (_, _, scope) in zip(headings[:MAX_STAGES], spans):
        stage_count = next(iter(SOURCE.finditer(scope)), None)
        first_sentence = re.split(r"[.!?;]\s", scope, maxsplit=1)[0].rstrip(".!? ")
        first_sentence = re.sub(r"^how\s+(?:the\s+)?|\s+should interact$", "", first_sentence, flags=re.I)
        pieces = re.split(r",\s*(?:and\s+)?|\s+and\s+", first_sentence)
        topics = tuple(piece.strip()[:100] for piece in pieces if piece.strip() and not SOURCE.search(piece))
        stages.append(StageRequirement(
            heading[2].strip(), scope, topics or (heading[2].strip(),),
            max(stage_floor, _number(stage_count["count"])) if stage_count else stage_floor,
            tuple(item.strip() for item in (heading[3] or "").split(",") if item.strip()),
            bool(stage_count and stage_count["exact"]),
        ))
    reports = list(REPORT.finditer(prompt))
    target = reports[0] if len(reports) == 1 else None
    filename = next((item for item in target.groups()[:3] if item), None) if target else None
    headings_request = re.search(r"\b(?:organize it into|include these sections)\s*:\s*([^.!?]+)", prompt, re.I)
    names = [name.strip() for name in headings_request[1].split(",") if name.strip()] if headings_request else []
    if len(names) > 1:
        names[-1] = re.sub(r"^and\s+", "", names[-1], flags=re.I)
    section_names = tuple(name for name in names if name)
    failures = re.search(rf"\b(?:at least\s+)?({AMOUNT})\s+(?:realistic\s+)?failure scenarios\b", prompt, re.I)
    integrity = re.search(rf"\b(?:at least\s+)?({AMOUNT})\s+(?:concrete\s+)?race-condition or payment-integrity scenarios\b", prompt, re.I)
    return ResearchRequirements(
        sources=_number(requested["count"]) if requested else 1,
        exact_sources=bool(requested and requested["exact"]),
        publishers=2 if re.search(r"\b(?:one organization|multiple (?:publishers|organizations)|different (?:publishers|organizations))\b", prompt, re.I) else 1,
        save_requested=bool(reports or SAVE_REQUEST.search(prompt)),
        report_filename=filename,
        workspace_root=bool(target and "workspace" in (target[4] or "").casefold()),
        stages=tuple(stages),
        omitted_stages=max(0, len(headings) - MAX_STAGES),
        sections=section_names,
        failure_scenarios=_number(failures[1]) if failures else 0,
        integrity_scenarios=_number(integrity[1]) if integrity else 0,
        save_partial=bool(
            re.search(r"\b(?:save|write)\b[^.!?;]{0,100}\bpartial (?:report|findings)\b|\bsave (?:it|the report) even if incomplete\b", prompt, re.I)
            and not re.search(r"\b(?:withhold|do not save)\b[^.!?;]{0,60}\b(?:report|file)\b", prompt, re.I)
        ),
    )
