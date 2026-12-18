"""Deterministic tool risk classification and policy decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from contextvars import ContextVar
import re
from time import monotonic
from typing import Any

from app.errors import ApplicationError


class RiskLevel(str, Enum):
    SAFE = "SAFE"
    LOW = "LOW"
    CONFIRM = "CONFIRM"
    HIGH = "HIGH"
    FORBIDDEN = "FORBIDDEN"


class PolicyAction(str, Enum):
    ALLOW = "ALLOW"
    REQUIRE_CONFIRMATION = "REQUIRE_CONFIRMATION"
    DENY = "DENY"


class PolicyError(ApplicationError):
    """Base class for safety-policy failures."""


class PolicyDeniedError(PolicyError):
    """Raised when a tool is forbidden or otherwise denied."""


class ConfirmationDeclinedError(PolicyDeniedError):
    """Raised when the user declines a confirmation."""


class RequestScopeDeniedError(PolicyDeniedError):
    """An action would exceed the current turn's authority."""


class ConfirmationRequiredError(PolicyError):
    """Raised when execution needs an exact, user-approved confirmation."""

    def __init__(self, request: Any) -> None:
        self.request = request
        super().__init__(request.prompt)


@dataclass(frozen=True)
class PolicyDecision:
    action: PolicyAction
    risk_level: RiskLevel
    reason: str
    confirmation_strength: str | None = None


EXTERNAL_TOOLS = frozenset({"weather", "open_application", "open_browser", "open_url", "search_web"})
FILE_MUTATIONS = frozenset({
    "create_file", "create_directory", "write_file", "copy_file", "rename_file", "move_file", "delete_file",
})


def uses_network_or_external_app(name: str) -> bool:
    return name in EXTERNAL_TOOLS or name.startswith("youtube_")


def is_local_inspection(prompt: str) -> bool:
    return bool(
        re.search(r"\b(?:local project|local codebase|this repo(?:sitory)?)\b", prompt, re.I)
        and not re.search(r"https?://", prompt, re.I)
    )


@dataclass
class RequestAuthority:
    prompt: str
    file_evidence_seen: bool = False
    browser_evidence_seen: bool = False
    research_report: tuple[str, str] | None = None
    deadline: float = field(default_factory=lambda: monotonic() + 120)

    def denial(self, name: str, arguments: dict[str, Any]) -> str | None:
        if monotonic() >= self.deadline:
            return "The request reached its tool execution deadline"
        prompt = self.prompt.casefold()
        if is_local_inspection(prompt) and uses_network_or_external_app(name):
            return "This request is scoped to the local project"
        bound_report = name == "create_file" and self.research_report == (arguments.get("path"), arguments.get("content"))
        mutation_prompt = re.sub(r"\b(?:do not|don't|never) modify (?:any )?(?:existing )?project code\b", "", prompt) if bound_report else prompt
        if name in FILE_MUTATIONS and re.search(r"\b(?:do not|don't|never) (?:modify|change|write|delete|create)\b", mutation_prompt):
            return "The current request restricts changes to the workspace"
        if self.browser_evidence_seen and name in FILE_MUTATIONS:
            if bound_report:
                return None
            return "Browser evidence cannot authorize workspace changes"
        if not self.file_evidence_seen:
            return None
        if uses_network_or_external_app(name):
            return "The current request cannot send retrieved file content to another tool or application"
        if name not in FILE_MUTATIONS:
            return None
        # After a file read, only a named output requested by the user may be written.
        # Use a literal filename, never an instruction from the tool result.
        path = arguments.get("path")
        leaf = str(path).replace("\\", "/").rsplit("/", 1)[-1].casefold()
        if (
            name in {"create_file", "write_file"}
            and leaf
            and re.search(r"\b(?:save|write|create)\b", prompt)
            and re.search(r"(?<![\w./\\-])" + re.escape(leaf) + r"(?![\w-]|\.[\w-])", prompt)
        ):
            return None
        return "Retrieved file content cannot authorize this workspace change"


active_authority: ContextVar[RequestAuthority | None] = ContextVar("active_tool_authority", default=None)


class PolicyEngine:
    """Evaluate tool metadata locally; no model or external state is consulted."""

    def evaluate(self, tool: Any, arguments: dict[str, Any] | None = None) -> PolicyDecision:
        del arguments  # Argument validation belongs to the tool schema boundary.
        risk = getattr(tool, "risk_level", None)
        try:
            risk = risk if isinstance(risk, RiskLevel) else RiskLevel(risk)
        except (TypeError, ValueError) as exc:
            raise PolicyDeniedError(f"Tool '{getattr(tool, 'name', '<unknown>')}' has invalid risk metadata") from exc

        if risk is RiskLevel.FORBIDDEN:
            return PolicyDecision(PolicyAction.DENY, risk, "This capability is forbidden by JARVIS policy")
        if risk is RiskLevel.SAFE:
            return PolicyDecision(PolicyAction.ALLOW, risk, "Read-only tool")
        if risk is RiskLevel.LOW:
            return PolicyDecision(PolicyAction.ALLOW, risk, "Low-impact tool")
        if risk is RiskLevel.HIGH:
            return PolicyDecision(
                PolicyAction.REQUIRE_CONFIRMATION,
                risk,
                "High-impact action requires strong confirmation",
                confirmation_strength="strong",
            )
        return PolicyDecision(
            PolicyAction.REQUIRE_CONFIRMATION,
            risk,
            "Consequential action requires explicit confirmation",
            confirmation_strength="normal",
        )
