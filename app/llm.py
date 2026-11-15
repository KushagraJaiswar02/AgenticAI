"""Provider-neutral LLM contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.errors import LLMProviderError

READ_FILE_AMBIGUITY_INSTRUCTION = "If read_file returns ambiguous, show the candidates as a numbered list and ask the user to pick. Never pick one yourself."
TOOL_USE_INSTRUCTION = (
    READ_FILE_AMBIGUITY_INSTRUCTION
    + " If a step has a delay, do not perform it. Say you cannot time it and offer to do it now."
    + " Statements about what the user is doing or feeling are not requests, so do not call a tool for them."
)


@dataclass(frozen=True)
class ToolDefinition:
    """Provider-neutral description of a tool the model may call."""

    name: str
    description: str
    parameters: dict[str, Any]
    risk_level: str = "SAFE"


@dataclass(frozen=True)
class ToolCall:
    """Structured tool request chosen by the LLM for a specific prompt."""

    name: str
    arguments: dict[str, Any]
    call_id: str | None = None
    _turn: ProviderTurn | None = field(default=None, repr=False, compare=False)
    _receipt: object | None = field(default=None, repr=False, compare=False)


@dataclass
class ProviderTurn:
    """Transport state carried by a single generation and its continuations."""

    manager_token: object | None = None
    provider_name: str | None = None
    receipt: object | None = None
    model: str | None = None
    backend_model: str | None = None
    backend_provider: str | None = None
    backend_endpoint: str | None = None
    messages: list[Any] = field(default_factory=list)
    tools: list[ToolDefinition] = field(default_factory=list)


@dataclass(frozen=True)
class LLMResponse:
    """Normalized response returned by any LLM provider."""

    text: str = ""
    tool_call: ToolCall | None = None
    recovered: bool = False


@dataclass(frozen=True)
class ConversationMessage:
    """Provider-neutral message from an earlier completed turn."""

    role: str
    content: str
    call_id: str | None = None


class LLMProvider(ABC):
    """Interface owned by JARVIS and consumed by the orchestrator."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        tools: list[ToolDefinition] | None = None,
        *,
        tool_call: ToolCall | None = None,
        tool_result: dict[str, Any] | None = None,
        think: bool | None = None,
        conversation: list[ConversationMessage] | None = None,
        images: list[str] | None = None,
        system_instruction: str | None = None,
    ) -> LLMResponse:
        """Generate a response for a prompt, optionally with available tools or a tool result."""
        raise NotImplementedError


def provider_failure(message: str, cause: Exception) -> LLMProviderError:
    """Build a safe provider failure without exposing provider details."""
    return LLMProviderError(message)
