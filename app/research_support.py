"""Support checks for command documentation requirements."""

import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit


COMMAND_REQUIREMENTS = frozenset({"git status", "git diff", "git diff --staged", "git log"})
STAGED_FLAG = re.compile(r"--(?:staged|cached)\b", re.I)
BARE_DIFF_FORM = re.compile(r"\bgit diff\s*\[\s*<options>\s*\]\s*\[\s*--\s*\]", re.I)


class Coverage(StrEnum):
    UNCOVERED = "UNCOVERED"
    PARTIALLY_COVERED = "PARTIALLY_COVERED"
    COVERED = "COVERED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class PassageAssessment:
    source_type: str
    support: str
    complete: bool
    claim: str = ""


def source_type(url: str) -> str:
    target = urlsplit(url)
    host = target.hostname or ""
    if (host in {"docs.stripe.com", "cheatsheetseries.owasp.org", "community.owasp.org", "www.rfc-editor.org",
                 "datatracker.ietf.org", "developer.mozilla.org", "docs.python.org"}
        or host in {"mongodb.com", "www.mongodb.com", "git-scm.com"} and target.path.startswith("/docs")):
        return "primary documentation"
    if host in {"dev.to", "medium.com", "stackoverflow.com"} or host.startswith("blog.") or "/blog/" in target.path:
        return "secondary commentary"
    return "unclassified source"


# Each pattern expresses a separate part of the claim, rather than related vocabulary.
CLAIM_CHECKS = {
    "csrf protection": (r"\b(?:csrf|cross.site request forgery)\b", r"\b(?:prevent|mitigat|protect|defen|reject|validat|verif|requir)\w*\b",
                        r"\b(?:csrf tokens?|anti.csrf tokens?|synchronizer tokens?|double.submit|origin (?:header|check)|referer (?:header|check)|samesite)\b"),
    "stock reservation": (r"\b(?:stock|inventory|units)\b", r"\b(?:reserv\w*|allocat\w*|hold\w*)\b",
                          r"\b(?:available|quantity|deduct\w*|conditional|cannot be sold|remaining)\b"),
    "reservation expiry": (r"\b(?:reserv\w*|hold\w*)\b", r"\b(?:expir\w*|timeout|time.to.live|deadline)\b",
                            r"\b(?:release\w*|restock\w*|return\w*|restore\w*)\b", r"\b(?:stock|inventory|units)\b"),
    "signature verification": (r"\bsignature\b|stripe-signature", r"\b(?:verify|verifies|validate|validates|constructevent)\b",
                               r"\b(?:raw (?:request |http )?body|unmodified (?:body|payload)|signing secret|endpoint secret|hmac)\b"),
}


def complete_prose(value: str) -> bool:
    text = value.strip().lstrip("- ")
    return bool(len(re.findall(r"\b\w+\b", text)) >= 4 and text[:1].isupper()
                and re.search(r"[.!?][\"')\]]?$", text) and not text.endswith("..."))


def assess_passage(topic: str, passage: str, url: str, *, heading: str | None = None,
                   clipped: bool = False) -> PassageAssessment:
    authority = source_type(url)
    if clipped:
        return PassageAssessment(authority, "context", False)
    key = topic.casefold()
    if key in COMMAND_REQUIREMENTS:
        return PassageAssessment(authority, "direct" if command_support(key, passage) else "context", True, passage)
    lines = [line.strip() for line in passage.splitlines() if line.strip()]
    if lines and heading and lines[0].casefold() == heading.strip().casefold():
        lines.pop(0)
    for line in lines:
        if not complete_prose(line) or re.search(r"\b(?:is mentioned|are mentioned|appear together|for more information)\b", line, re.I):
            continue
        if checks := CLAIM_CHECKS.get(key):
            if authority != "secondary commentary" and all(re.search(check, line, re.I) for check in checks):
                return PassageAssessment(authority, "direct", True, line)
        elif objective_prose_support(topic, line, None):
            return PassageAssessment(authority, "direct", True, line)
    return PassageAssessment(authority, "context", any(complete_prose(line) for line in lines))


def opposing_claims(first: str, second: str) -> bool:
    """Recognize explicit contradictory recommendations about the same assertion."""
    negation = re.compile(r"\b(?:must|should|can) not\b")
    def comparable(text: str) -> str:
        return re.sub(r"\W+", " ", re.sub(r"\bnot\b", "", text.casefold())).strip()
    return bool(negation.search(first.casefold())) != bool(negation.search(second.casefold())) and comparable(first) == comparable(second)


def related_objectives(first: str, second: str) -> bool:
    required = lambda text: set(re.findall(r"[a-z]{4,}", text.casefold())) - {"with", "from", "about", "using", "their"}
    return bool(required(first) & required(second))


def command_support(topic: str, text: str) -> bool:
    text = " ".join(text.casefold().split())
    index = bool(re.search(r"(?<![-\w])(?:index|stag(?:ed|ing area))\b", text))
    working = bool(re.search(r"\bworking (?:tree|directory)\b", text))
    comparison = bool(re.search(r"\b(?:changes?|differ\w*|compar\w*)\b", text))
    if topic == "git diff":
        if STAGED_FLAG.search(text) or "--no-index" in text or not (index and comparison):
            return False
        if BARE_DIFF_FORM.search(text) and "relative to the index" in text:
            return True
        return bool(working and re.search(r"\bworking (?:tree|directory)\b.{0,35}\band (?:the )?index\b", text)
                    and not re.search(r"\bor a tree\b|\btwo trees\b|\bmerge commits?\b", text))
    if topic == "git diff --staged":
        return bool(STAGED_FLAG.search(text) and index and comparison and re.search(r"\b(?:head|commit)\b", text))
    if topic == "git status":
        return bool(index and working and comparison and re.search(r"\bhead\b", text)
                    and re.search(r"\b(?:paths?|files?)\b", text))
    if topic == "git log":
        return bool(re.search(r"\b(?:show\w*|display\w*|list\w*)\b.{0,55}\bcommit (?:log|history|information)\w*\b", text))
    return False


def objective_prose_support(topic: str, passage: str, heading: str | None) -> bool:
    """Require the matched phrase or its terms in substantive text below the heading."""
    lines = passage.splitlines()
    if lines and heading and lines[0].strip().casefold() == heading.strip().casefold():
        lines = lines[1:]
    terms = set(re.findall(r"\b[\w-]+\b", topic.casefold())) - {"a", "an", "the", "and", "or", "for", "of", "to", "how", "in"}
    for line in lines:
        words = re.findall(r"\b[\w-]+\b", line.casefold())
        if len(words) >= max(4, len(terms) + 1) and terms and terms <= set(words):
            return True
    return False
