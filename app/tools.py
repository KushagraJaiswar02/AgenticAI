"""Minimal V0.2 tool abstraction and the first concrete WeatherTool."""

from __future__ import annotations

import ast
import json
import logging
import os
import operator
import platform
import re
import shutil
import subprocess
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from datetime import date, datetime
from hashlib import sha256
from typing import Any, Callable, Iterable

import httpx
from app import metrics
from pydantic import BaseModel, ValidationError

from app.errors import ApplicationError
from app.llm import ToolDefinition
from app.audit import AuditLogger
from app.policy import RequestScopeDeniedError, active_authority, uses_network_or_external_app
from app.confirmation import ConfirmationManager, ConfirmationRequest
from app.filesystem_security import FilesystemBoundaryError
from app.research_budget import ResearchLimitReached
from app.policy import (
    ConfirmationDeclinedError,
    ConfirmationRequiredError,
    PolicyAction,
    PolicyDeniedError,
    PolicyEngine,
    RiskLevel,
)


class ToolError(ApplicationError):
    """Raised when a tool registration or execution fails."""


class UnknownToolError(ToolError):
    """Raised when a tool name is not registered."""


class ToolArgumentError(ToolError):
    """Raised when a tool receives malformed arguments."""


class ToolExecutionError(ToolError):
    """Raised when a tool fails while executing."""


class DuplicateToolActionError(ToolError):
    """An equivalent state-changing action already completed in this turn."""


@dataclass(frozen=True)
class ToolExecutionResult:
    """Normalized result returned from a tool execution."""

    success: bool
    data: dict[str, Any] | None = None
    error: str | None = None
    tool_name: str | None = None

    @property
    def result(self) -> dict[str, Any] | None:
        """Canonical result payload while preserving the existing data API."""
        return self.data

    def as_dict(self) -> dict[str, Any]:
        return {"success": self.success, "tool_name": self.tool_name, "result": self.data, "error": self.error}


class Tool(ABC):
    """Abstract tool contract for JARVIS V0.2."""

    name: str = ""
    description: str = ""
    input_model: type[BaseModel] | None = None
    risk_level: RiskLevel = RiskLevel.SAFE

    def normalize_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return dict(arguments)

    def replay_arguments(self, arguments: BaseModel) -> dict[str, Any]:
        """Describe the validated action for within-turn duplicate detection."""
        return arguments.model_dump(mode="json")

    def preflight(self, arguments: dict[str, Any]) -> None:
        del arguments

    def confirmation_prompt(self, arguments: dict[str, Any]) -> str | None:
        del arguments
        return None

    @abstractmethod
    def execute(self, arguments: BaseModel | dict[str, Any]) -> ToolExecutionResult:
        """Execute the tool with validated arguments."""
        raise NotImplementedError

    def call(
        self, arguments: dict[str, Any], *,
        run_dependency: Callable[[str, dict[str, Any]], ToolExecutionResult] | None = None,
    ) -> ToolExecutionResult:
        """Validate the payload and delegate to the tool implementation."""
        if self.input_model is None:
            raise ToolArgumentError(f"Tool '{self.name}' does not define an input model")
        try:
            validated = self.input_model.model_validate(arguments)
        except ValidationError as exc:
            raise ToolArgumentError(f"Tool '{self.name}' received invalid arguments") from exc
        if run_dependency is not None:
            return self.execute_with_dependencies(validated, run_dependency)
        return self.execute(validated)

    def execute_with_dependencies(
        self, arguments: BaseModel,
        run_dependency: Callable[[str, dict[str, Any]], ToolExecutionResult],
    ) -> ToolExecutionResult:
        """Run after authorization and validation, with registry access for prerequisites."""
        return self.execute(arguments)


class ToolRegistry:
    """Maintain a small set of explicitly registered tools."""

    def __init__(self, tools: Iterable[Tool] | None = None, *, policy_engine: PolicyEngine | None = None, confirmation_manager: ConfirmationManager | None = None, audit_logger: AuditLogger | None = None, network_disabled: bool = False) -> None:
        self._tools: dict[str, Tool] = {}
        self.policy_engine = policy_engine or PolicyEngine()
        self.confirmation_manager = confirmation_manager or ConfirmationManager()
        self.audit_logger = audit_logger or AuditLogger()
        self.network_disabled = network_disabled
        self._logger = logging.getLogger("jarvis.tools")
        if tools:
            for tool in tools:
                self.register(tool)

    def register(self, tool: Tool) -> None:
        """Register a tool by name, rejecting duplicates."""
        if not isinstance(tool, Tool):
            raise ToolError("Only Tool instances may be registered")
        if tool.name in self._tools:
            raise ToolError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        """Return a tool if it exists."""
        return self._tools.get(name)

    def list(self) -> list[str]:
        """Return the names of all registered tools."""
        return sorted(self._tools)

    def definitions(self) -> list[ToolDefinition]:
        """Expose the registry's tool schemas to provider-neutral LLM calls."""
        def schema_for(model):
            if model is None:
                return {"type": "object", "properties": {}}
            schema = model.model_json_schema()
            def clean(value):
                if isinstance(value, dict):
                    return {key: clean(item) for key, item in value.items() if key not in {"title", "default"}}
                if isinstance(value, list):
                    return [clean(item) for item in value]
                return value
            return clean(schema)
        return [ToolDefinition(name=tool.name, description=tool.description,
                               parameters=schema_for(tool.input_model), risk_level=tool.risk_level.value)
                for tool in self._tools.values()]

    def execute(self, name: str, arguments: dict[str, Any], **kwargs) -> ToolExecutionResult:
        call_id = str(uuid.uuid4())
        parent = metrics.parent_tool.get()
        token = metrics.parent_tool.set(call_id)
        started = time.perf_counter()
        result = None
        error = None
        try:
            with metrics.timed_phase("tool"):
                result = self._execute_instrumented(name, arguments, **kwargs)
            return result
        except BaseException as exc:
            error = exc
            if isinstance(exc, (FilesystemBoundaryError, PolicyDeniedError)) and not hasattr(exc, "tool_name"):
                exc.tool_name = name
            raise
        finally:
            metrics.parent_tool.reset(token)
            try:
                ctx = metrics.task.get()
                item = dict(type="tool_call", ts=metrics.now(), task_id=ctx["id"] if ctx else None,
                            tool_call_id=call_id, parent_tool_call_id=parent, tool_name=name,
                            duration_ms=round((time.perf_counter() - started) * 1000, 2),
                            success=bool(result and result.success), error_type=type(error).__name__ if error else None)
                data = result.data if result and isinstance(result.data, dict) else {}
                status = data.get("status")
                item.update(
                    result_status=status if status in (
                        "partial", "created", "written", "moved", "deleted", "opened", "navigated",
                        "available", "blocked", "timeout", "needs_choice", "ambiguous", "not_found",
                    ) else None,
                    http_status=data.get("http_status") if type(data.get("http_status")) is int else None,
                )
                if ctx:
                    ctx["tools"].append(item)
                metrics.write(item)
            except Exception:
                metrics.count_error()

    def _execute_instrumented(self, name: str, arguments: dict[str, Any], *, request_id: str | None = None, confirmation_response: str | None = None, confirmation_request: ConfirmationRequest | None = None, provider: str | None = None, completed_actions: set[str] | None = None) -> ToolExecutionResult:
        """Execute through the sole policy-enforced registry path."""
        tool = self.get(name)
        if tool is None:
            raise UnknownToolError(f"Tool '{name}' is not registered")
        if self.network_disabled and uses_network_or_external_app(name):
            raise PolicyDeniedError("Network and external application tools are disabled")
        arguments = tool.normalize_arguments(arguments)
        authority = active_authority.get()
        if authority is not None:
            reason = authority.denial(name, arguments)
            if reason:
                self.audit_logger.record(request_id=request_id, tool_name=name,
                                         execution_result="denied", reason="outside_request_scope")
                raise RequestScopeDeniedError(reason)
        replay_key = None
        if completed_actions is not None and tool.risk_level != RiskLevel.SAFE and tool.input_model is not None:
            try:
                validated = tool.input_model.model_validate(arguments)
            except ValidationError:
                # Keep the existing preflight, policy, and schema-error paths.
                pass
            else:
                replay_key = json.dumps([name, tool.replay_arguments(validated)], sort_keys=True)
                if replay_key in completed_actions:
                    self.audit_logger.record(
                        request_id=request_id, tool_name=name, risk_level=tool.risk_level.value,
                        execution_result="not_executed", reason="duplicate_action", provider=provider,
                    )
                    raise DuplicateToolActionError(f"The same {name} action already completed in this turn")
        tool.preflight(arguments)
        action_id = request_id or (confirmation_request.action_id if confirmation_request else str(uuid.uuid4()))
        started = time.perf_counter()
        decision = self.policy_engine.evaluate(tool, arguments)
        confirmation_required = decision.action is PolicyAction.REQUIRE_CONFIRMATION
        confirmation_result: str | None = None
        request = None
        if decision.action is PolicyAction.DENY:
            self.audit_logger.record(request_id=action_id, tool_name=name, risk_level=decision.risk_level.value, arguments="[REDACTED]", policy_decision=decision.action.value, confirmation_required=False, confirmation_result=None, execution_result="denied", provider=provider, duration=time.perf_counter() - started)
            raise PolicyDeniedError(decision.reason)
        if confirmation_required:
            request = confirmation_request or self.confirmation_manager.create_request(name, arguments, action_id, decision.risk_level, strong=decision.risk_level is RiskLevel.HIGH, prompt=tool.confirmation_prompt(arguments))
            if confirmation_response is None or confirmation_request is None:
                self.audit_logger.record(request_id=action_id, tool_name=name, risk_level=decision.risk_level.value, arguments="[REDACTED]", policy_decision=decision.action.value, confirmation_required=True, confirmation_result="pending", execution_result="not_executed", provider=provider, duration=time.perf_counter() - started)
                raise ConfirmationRequiredError(request)
            approved = self.confirmation_manager.approve(request, confirmation_response, tool_name=name, arguments=arguments, action_id=action_id, risk_level=decision.risk_level)
            confirmation_result = "approved" if approved else "rejected"
            if not approved:
                self.audit_logger.record(request_id=action_id, tool_name=name, risk_level=decision.risk_level.value, arguments="[REDACTED]", policy_decision=decision.action.value, confirmation_required=True, confirmation_result=confirmation_result, execution_result="not_executed", provider=provider, duration=time.perf_counter() - started)
                if confirmation_response.strip().lower() in {"", "n", "no", "cancel"}:
                    raise ConfirmationDeclinedError("Cancelled, nothing was changed.")
                raise PolicyDeniedError("Confirmation was rejected, expired, or did not match this exact action")
        execution_state = "failed"
        navigation_audit = {}
        try:
            result = tool.call(
                arguments,
                run_dependency=lambda dependency, args: self.execute(
                    dependency, args, request_id=action_id, provider=provider,
                ),
            )
            if not isinstance(result, ToolExecutionResult):
                raise ToolExecutionError(f"Tool '{name}' returned an invalid result structure")
            result = replace(result, tool_name=name)
            ctx = metrics.task.get()
            if ctx is not None and result.success and name in {"create_file", "write_file", "read_file"}:
                data = result.data or {}
                path = data.get("path")
                content = data.get("content") if name == "read_file" else arguments.get("content", "")
                if isinstance(path, str) and isinstance(content, str):
                    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
                    digest = sha256(normalized.encode()).hexdigest()
                    if name == "read_file":
                        ctx.setdefault("verified_reads", {})[path] = digest
                        headings = list(re.finditer(r"^#{1,6}[ \t]+(.+)$", normalized, re.M))
                        ctx.setdefault("verified_sections", {})[path] = {
                            heading[1].strip().casefold() for index, heading in enumerate(headings)
                            if re.search(r"\w", normalized[heading.end():headings[index + 1].start() if index + 1 < len(headings) else len(normalized)])
                        }
                    else:
                        ctx.setdefault("artifact_writes", {})[path] = digest
                        ctx.get("verified_reads", {}).pop(path, None)
            if authority is not None and name == "get_page_content" and result.success:
                authority.browser_evidence_seen = True
            execution_state = "completed" if result.success else "failed"
            if name in {"open_url", "search_web"} and result.data:
                status = result.data.get("http_status")
                if type(status) is int and 400 <= status <= 599:
                    navigation_audit["http_status"] = status
                elif result.data.get("status") == "timeout":
                    navigation_audit["reason"] = "navigation_timeout"
            if name == 'youtube_play' and result.data and isinstance(result.data.get('verification_checks'), dict):
                checks = result.data['verification_checks']
                navigation_audit['playback_checks'] = {key: bool(checks.get(key)) for key in ('title', 'channel', 'playing')}
            if result.success and replay_key is not None:
                completed_actions.add(replay_key)
            # Side-effect-free registration is scoped to the active conversation.
            # Never allow an index or adapter failure to change the tool outcome.
            try:
                from app.entity_registration import active_conversation, register_outcome
                state = active_conversation.get()
                if state is not None:
                    register_outcome(state, name, arguments, result, execution_state, action_id,
                                     state.entities._now(), tool)
            except Exception as exc:
                self._logger.warning("entity registration failed tool=%s error_type=%s", name, type(exc).__name__)
            return result
        except (ToolExecutionError, ResearchLimitReached):
            raise
        except ApplicationError:
            raise
        except Exception as exc:  # pragma: no cover - defensive fallback
            raise ToolExecutionError(f"Tool '{name}' failed unexpectedly") from exc
        finally:
            self.audit_logger.record(request_id=action_id, tool_name=name, risk_level=decision.risk_level.value, arguments="[REDACTED]", policy_decision=decision.action.value, confirmation_required=confirmation_required, confirmation_result=confirmation_result, execution_result=execution_state, provider=provider, duration=time.perf_counter() - started, **navigation_audit)



class WeatherInput(BaseModel):
    """Input schema for the weather lookup tool."""

    location: str


class WeatherTool(Tool):
    """Fetch the current weather for a location using Open-Meteo."""

    name = "weather"
    description = "Get the current weather for a specific location."
    input_model = WeatherInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: WeatherInput | dict[str, Any]) -> ToolExecutionResult:
        location = arguments.location.strip() if isinstance(arguments, WeatherInput) else str(arguments["location"]).strip()
        if not location:
            raise ToolArgumentError("Weather tool requires a non-empty location")

        try:
            geocode_response = httpx.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": location, "count": 1, "language": "en", "format": "json"},
                timeout=10,
            )
            geocode_response.raise_for_status()
            geocode_payload = geocode_response.json()
            results = geocode_payload.get("results") or []
            if not results:
                raise ToolExecutionError(f"No weather data found for '{location}'")
            location_data = results[0]
            latitude = location_data.get("latitude")
            longitude = location_data.get("longitude")
            if latitude is None or longitude is None:
                raise ToolExecutionError(f"Weather lookup for '{location}' failed")

            forecast_response = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code",
                    "timezone": "auto",
                },
                timeout=10,
            )
            forecast_response.raise_for_status()
            forecast_payload = forecast_response.json()
            current = forecast_payload.get("current") or {}
            if not current:
                raise ToolExecutionError(f"Weather lookup for '{location}' failed")

            return ToolExecutionResult(
                success=True,
                data={
                    "location": location,
                    "latitude": latitude,
                    "longitude": longitude,
                    "temperature_c": current.get("temperature_2m"),
                    "apparent_temperature_c": current.get("apparent_temperature"),
                    "humidity_percent": current.get("relative_humidity_2m"),
                    "wind_kph": current.get("wind_speed_10m"),
                    "weather_code": current.get("weather_code"),
                },
            )
        except Exception as exc:
            if isinstance(exc, ToolExecutionError):
                raise
            raise ToolExecutionError(f"Weather service unavailable for '{location}'") from exc


class EmptyInput(BaseModel):
    """Input schema for tools that require no arguments."""


class TimeTool(Tool):
    """Return the current local time."""

    name = "time"
    description = "Get the current local time."
    input_model = EmptyInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: EmptyInput | dict[str, Any]) -> ToolExecutionResult:
        try:
            return ToolExecutionResult(
                success=True,
                data={"time": datetime.now().strftime("%H:%M:%S"), "timezone": "local"},
            )
        except Exception as exc:
            raise ToolExecutionError("Unable to read the local time") from exc


class DateTool(Tool):
    """Return the current local date."""

    name = "date"
    description = "Get today's local date."
    input_model = EmptyInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: EmptyInput | dict[str, Any]) -> ToolExecutionResult:
        try:
            current = date.today()
            return ToolExecutionResult(
                success=True,
                data={"date": current.isoformat(), "day": current.strftime("%A")},
            )
        except Exception as exc:
            raise ToolExecutionError("Unable to read the local date") from exc


class CalculatorInput(BaseModel):
    """Input schema for safe arithmetic evaluation."""

    expression: str


class CalculatorTool(Tool):
    """Evaluate a deliberately restricted arithmetic expression."""

    name = "calculator"
    description = "Evaluate an arithmetic expression."
    input_model = CalculatorInput
    risk_level = RiskLevel.SAFE

    _BINARY_OPERATORS = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Mod: operator.mod,
    }
    _UNARY_OPERATORS = {ast.UAdd: operator.pos, ast.USub: operator.neg}

    def execute(self, arguments: CalculatorInput | dict[str, Any]) -> ToolExecutionResult:
        expression = (
            arguments.expression
            if isinstance(arguments, CalculatorInput)
            else str(arguments.get("expression", ""))
        ).strip()
        if not expression:
            raise ToolArgumentError("Calculator requires a non-empty expression")

        try:
            tree = ast.parse(expression, mode="eval")
            result = self._evaluate(tree.body)
        except ToolArgumentError:
            raise
        except ZeroDivisionError as exc:
            raise ToolExecutionError("Calculator cannot divide by zero") from exc
        except (SyntaxError, TypeError, ValueError) as exc:
            raise ToolExecutionError("Calculator expression is invalid or unsafe") from exc
        except Exception as exc:
            raise ToolExecutionError("Calculator failed to evaluate the expression") from exc

        return ToolExecutionResult(
            success=True,
            data={"expression": expression, "result": result},
        )

    @classmethod
    def _evaluate(cls, node: ast.AST) -> int | float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in cls._BINARY_OPERATORS:
            return cls._BINARY_OPERATORS[type(node.op)](
                cls._evaluate(node.left),
                cls._evaluate(node.right),
            )
        if isinstance(node, ast.UnaryOp) and type(node.op) in cls._UNARY_OPERATORS:
            return cls._UNARY_OPERATORS[type(node.op)](cls._evaluate(node.operand))
        raise ToolExecutionError("Calculator expression is invalid or unsafe")


class SystemInfoTool(Tool):
    """Return non-sensitive local runtime information."""

    name = "system_info"
    description = "Get operating system and runtime information."
    input_model = EmptyInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: EmptyInput | dict[str, Any]) -> ToolExecutionResult:
        try:
            return ToolExecutionResult(
                success=True,
                data={
                    "os": platform.system(),
                    "platform": platform.platform(),
                    "architecture": platform.machine(),
                    "python_version": platform.python_version(),
                },
            )
        except Exception as exc:
            raise ToolExecutionError("Unable to read system information") from exc


class OpenApplicationInput(BaseModel):
    """Input schema for the allowlisted application launcher."""

    name: str


class OpenApplicationTool(Tool):
    """Launch only explicitly allowlisted desktop applications."""

    name = "open_application"
    description = "Open an allowlisted desktop application by name."
    input_model = OpenApplicationInput
    risk_level = RiskLevel.LOW
    _ALLOWLIST = {"brave"}

    def execute(
        self,
        arguments: OpenApplicationInput | dict[str, Any],
    ) -> ToolExecutionResult:
        requested = (
            arguments.name
            if isinstance(arguments, OpenApplicationInput)
            else str(arguments.get("name", ""))
        ).strip().lower()
        if requested not in self._ALLOWLIST:
            return ToolExecutionResult(
                success=False,
                error=f"Application '{requested}' is not allowlisted",
            )

        executable = self._find_executable(requested)
        if executable is None:
            return ToolExecutionResult(
                success=False,
                error=f"Application '{requested}' was not found",
            )
        try:
            subprocess.Popen([executable], shell=False)
        except OSError as exc:
            raise ToolExecutionError(
                f"Unable to launch application '{requested}'"
            ) from exc
        return ToolExecutionResult(
            success=True,
            data={"application": requested, "status": "launched"},
        )

    @staticmethod
    def _find_executable(name: str) -> str | None:
        if name != "brave":
            return None
        discovered = shutil.which("brave") or shutil.which("brave.exe")
        if discovered:
            return discovered
        candidates = (
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        )
        return next((candidate for candidate in candidates if os.path.exists(candidate)), None)
