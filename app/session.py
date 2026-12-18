"""Session-scoped conversation and filesystem state."""

from __future__ import annotations

import json
import re
import shlex
import time
import uuid
import os
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from datetime import datetime

from app.confirmation import ConfirmationRequest
from app.entity_context import EntityIndex
from app.filesystem_context import FilesystemContext
from app.browser_context import BrowserContext
from app.browser_security import BROWSER_TOOL_NAMES
from app.llm import ConversationMessage, ToolCall
from app.path_resolver import PathResolver
from app.youtube_identity import YOUTUBE_TOOLS
from app.youtube.state import YouTubeState
from app.tool_result_compaction import compact_tool_result

YOUTUBE_SESSION_TOOLS = YOUTUBE_TOOLS | {"youtube_open_channel", "youtube_channel_latest_video", "youtube_list_playlists", "youtube_play", "youtube_status", "youtube_pause", "youtube_resume", "youtube_seek", "youtube_video_details"}
YOUTUBE_SESSION_TOOLS |= {'youtube_like', 'youtube_dislike', 'youtube_clear_rating'}
YOUTUBE_SESSION_TOOLS |= {'youtube_discover'}
HISTORY_TOKEN_BUDGET = 6000
# Conservative calibration: observed actual/estimate reached 1.016 in sampled Gemini calls.
HISTORY_ESTIMATE_FACTOR = 1.05


@dataclass
class PendingConfirmation:
    tool_name: str
    arguments: dict[str, Any]
    request: ConfirmationRequest


@dataclass
class PendingClarification:
    original_request: str
    intent: str
    action: str
    arguments: dict[str, Any]
    missing_slot: str
    candidates: list[dict[str, str]]
    request_id: str
    conversation_id: str
    created_at: float = field(default_factory=time.time)
    status: str = "awaiting_user"
    question_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @property
    def options(self):
        return self.candidates

    @property
    def owning_tool(self):
        return self.action


def resolve_clarification(answer: str, candidates: list[dict[str, str]]) -> tuple[str, dict[str, str] | None]:
    text = " ".join(answer.casefold().split()).strip(" .,!?")
    text = __import__("re").sub(r"\bepisode one\b", "episode 1", text)
    words = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
    match = __import__("re").search(r"\b(\d+|first|1st|second|2nd|third|3rd|fourth|4th)\b", text)
    if match:
        n = int(match[1]) if match[1].isdigit() else words[match[1]]
        if 1 <= n <= len(candidates):
            return "ordinal", candidates[n - 1]
    tokens = set(__import__("re").findall(r"[\w]+", text)) - {"the", "one", "video", "session", "please", "in", "on", "choose", "select", "that"}
    scored = []
    for candidate in candidates:
        aliases = [candidate.get("id", ""), candidate.get("label", ""), candidate.get("app", "")]
        aliases = [__import__("re").sub(r"\bepisode one\b", "episode 1", str(a).casefold()) for a in aliases if a]
        exact = any(text == a for a in aliases)
        meaningful = set().union(*(set(__import__("re").findall(r"[\w]+", a)) for a in aliases))
        overlap = len(tokens & meaningful)
        if exact or (tokens and tokens <= meaningful):
            scored.append((100 if exact else overlap, candidate))
    if not scored:
        return "no_match", None
    highest = max(x[0] for x in scored)
    matches = [candidate for score, candidate in scored if score == highest]
    return ("exact" if highest == 100 else "partial", matches[0]) if len(matches) == 1 else ("ambiguous", None)


@dataclass
class ConversationState:
    filesystem_context: FilesystemContext | None = None
    browser_context: BrowserContext | None = None
    youtube: YouTubeState = field(default_factory=YouTubeState)
    message_history: list[ConversationMessage] = field(default_factory=list)
    pending_tool_events: list[ConversationMessage] = field(default_factory=list)
    history_limit: int = 10
    pending_confirmation: PendingConfirmation | None = None
    conversation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    pending_clarification: PendingClarification | None = None
    clarification_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("JARVIS_CLARIFICATION_TIMEOUT_SECONDS", "600")))
    entity_ttl_seconds: float = 3600
    entity_max_count: int = 50
    entity_clock: Callable[[], datetime] | None = field(default=None, repr=False, compare=False)
    _entity_index: EntityIndex = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._entity_index = EntityIndex(self.conversation_id, ttl_seconds=self.entity_ttl_seconds,
                                         max_entities=self.entity_max_count, clock=self.entity_clock)

    @property
    def entities(self) -> EntityIndex:
        if self._entity_index._owner != self.conversation_id:
            raise ValueError("conversation identity changed after entity index creation")
        return self._entity_index

    def clear_entity_context(self) -> None:
        """Discard entity references without changing pending or operational state."""
        self._entity_index.clear()

    def close(self) -> None:
        """End the entity-reference lifecycle; operational resources have their own owners."""
        self._entity_index.close()

    def record_turn(self, user_message: str, assistant_message: str, *, tool_events: list[ConversationMessage] | None = None) -> None:
        events = self.pending_tool_events if tool_events is None else tool_events
        if any(event.content.split(" ", 2)[1] in BROWSER_TOOL_NAMES
               for event in events if event.content.startswith("TOOL_CALL ")):
            user_message = "[Browser request omitted from history]"
            assistant_message = "[Browser response omitted from history]"
        if any(event.content.split(" ", 2)[1] in YOUTUBE_SESSION_TOOLS
               for event in events if event.content.startswith("TOOL_CALL ")):
            user_message = "[YouTube request omitted from history]"
            assistant_message = "[YouTube response omitted from history]"
        self.message_history[:] = self._stub_tool_results(self.message_history, keep_ambiguous=False)
        self.message_history.append(ConversationMessage("user", user_message))
        self.message_history.extend(self._stub_tool_results(events, keep_ambiguous=True))
        events.clear()
        self.message_history.append(ConversationMessage("assistant", assistant_message))
        self._trim_message_history()

    def record_tool_call(self, tool_name: str, arguments: dict[str, Any], *, events: list[ConversationMessage] | None = None, call_id: str | None = None) -> None:
        target = self.pending_tool_events if events is None else events
        if tool_name in BROWSER_TOOL_NAMES | YOUTUBE_SESSION_TOOLS:
            arguments = {"redacted": True}
        target.append(ConversationMessage("assistant", f"TOOL_CALL {tool_name} {json.dumps(arguments, sort_keys=True, default=str)}", call_id))

    def record_tool_result(self, tool_name: str, result: dict[str, Any], *, events: list[ConversationMessage] | None = None, call_id: str | None = None) -> None:
        target = self.pending_tool_events if events is None else events
        result = compact_tool_result(tool_name, result)
        if tool_name in BROWSER_TOOL_NAMES | YOUTUBE_SESSION_TOOLS:
            data = result.get("result")
            data = data if isinstance(data, dict) else result
            result = {key: data[key] for key in ("status", "http_status") if key in data}
            if "success" in data:
                result["success"] = data["success"]
        target.append(ConversationMessage("assistant", f"TOOL_RESULT {tool_name} {json.dumps(result, sort_keys=True, default=str)}", call_id))

    def recent_messages(self, max_turns: int | None = None) -> list[ConversationMessage]:
        """Return bounded prior dialogue plus factual tool events in order."""
        limit = max_turns if max_turns is not None else self.history_limit
        if limit <= 0:
            return []
        return self._bounded_history(self._stub_tool_results(self.message_history), limit * 2)

    @staticmethod
    def _stub_tool_results(messages: list[ConversationMessage], *, keep_ambiguous: bool = True) -> list[ConversationMessage]:
        output = []
        last_args: dict[str, Any] = {}
        for message in messages:
            if message.content.startswith('TOOL_CALL '):
                try:
                    last_args = json.loads(message.content.split(' ', 2)[2])
                except (ValueError, IndexError):
                    last_args = {}
            if message.content.startswith('TOOL_RESULT '):
                _, name, *parts = message.content.split(' ', 2)
                content = parts[0] if parts else ''
                if keep_ambiguous and name == 'read_file':
                    try:
                        data = json.loads(content)
                        if data.get('status') == 'ambiguous' or (isinstance(data.get('result'), dict) and data['result'].get('status') == 'ambiguous'):
                            output.append(message)
                            continue
                    except (ValueError, AttributeError):
                        pass
                if not content.startswith('[') or not content.endswith('omitted from history]'):
                    path = str(last_args.get('path', '')).replace('\\', '/').rsplit('/', 1)[-1]
                    label = f'{name}({path})' if path else name
                    message = ConversationMessage(message.role, f'TOOL_RESULT {name} [{label}: {len(content)} chars, omitted from history]', message.call_id)
            output.append(message)
        return output

    def _trim_message_history(self) -> None:
        self.message_history[:] = self._bounded_history(self._stub_tool_results(self.message_history), self.history_limit * 2)

    @staticmethod
    def _bounded_history(messages: list[ConversationMessage], message_limit: int) -> list[ConversationMessage]:
        exchanges: list[list[ConversationMessage]] = []
        for message in messages:
            if message.role == 'user' or not exchanges:
                exchanges.append([])
            exchanges[-1].append(message)
        def cost() -> int:
            encoded = json.dumps([{'role': m.role, 'content': m.content} for group in exchanges for m in group], ensure_ascii=False)
            return math.ceil(len(encoded) / 4 * HISTORY_ESTIMATE_FACTOR)
        while exchanges and (sum(map(len, exchanges)) > message_limit or cost() > HISTORY_TOKEN_BUDGET):
            exchanges.pop(0)
        return [message for exchange in exchanges for message in exchange]

    def prepare_tool_call(self, tool_call: ToolCall, user_message: str) -> ToolCall:
        """Preserve explicit turn arguments and resolve pronoun targets structurally."""
        arguments = dict(tool_call.arguments)
        tokens = self._tokens(user_message)
        lowered = self._lower_tokens(tokens)
        if tool_call.name in {"create_file", "create_directory"}:
            target = self._target_after(tokens, {"in", "inside", "into", "to"})
            if target and "location" not in arguments:
                arguments["location"] = target
            quoted = self._quoted_values(user_message)
            if tool_call.name == "create_file" and quoted and "content" not in arguments:
                arguments["content"] = quoted[-1]
        elif tool_call.name == "write_file":
            quoted = self._quoted_values(user_message)
            if quoted:
                arguments["content"] = quoted[-1]
            if self._mentions_recent_file(lowered):
                arguments["path"] = "file we just created"
            else:
                target = self._target_after(tokens, {"to", "in", "into"}, skip_numeric_range=True)
            if not self._mentions_recent_file(lowered) and target:
                arguments["path"] = target
            elif arguments.get("path") == arguments.get("content"):
                arguments["path"] = "it"
        elif tool_call.name in {"read_file", "delete_file", "list_directory"}:
            target_tokens = tokens
            if tool_call.name == "read_file":
                target_tokens = tokens[lowered.index("read") + 1:] if "read" in lowered else []
            target = self._target_after(target_tokens, {"to", "in", "from"})
            path = arguments.get("path")
            pronoun = any(
                token == "it" or (
                    token in {"this", "that"}
                    and (index == len(lowered) - 1 or lowered[index + 1] in {"file", "folder", "directory"})
                )
                for index, token in enumerate(lowered)
            )
            if tool_call.name == "list_directory" and any(
                f"{word} {noun}" in " ".join(lowered) for word in ("this", "that") for noun in ("folder", "directory")
            ):
                arguments["path"] = "this folder"
            elif tool_call.name == "list_directory" and "this project" in " ".join(lowered):
                if path in {"it", "this", "that", "this project"}:
                    arguments.pop("path")
            elif pronoun:
                arguments["path"] = "it"
            elif not path and target:
                arguments["path"] = target
            elif path and target and self._is_bare_basename(path):
                arguments["path"] = str(Path(target) / path)
        elif tool_call.name == "search_files":
            explicit_location = self._target_after(tokens, {"in", "inside", "under", "at"})
            if explicit_location:
                explicit_location = re.sub(r"^(?P<location>(?:my |the |current )?workspace)\s+(?:that|which)\b.*", r"\g<location>", explicit_location, flags=re.I)
                arguments["root"] = explicit_location
            elif self.filesystem_context is not None:
                arguments["root"] = str(self.filesystem_context.search_root())
        elif tool_call.name == "change_directory":
            target = self._target_after(tokens, {"to", "inside", "in", "into"})
            if target and not (arguments.get("location") or arguments.get("path")):
                arguments["location"] = target.removesuffix(" folder").removesuffix(" directory")
        elif tool_call.name in {"rename_file", "move_file"}:
            destination = self._target_after(tokens, {"to", "into"})
            if destination:
                arguments["destination"] = destination
            if any(token in {"it", "this", "that"} for token in lowered):
                arguments["source"] = "it"
        return ToolCall(name=tool_call.name, arguments=arguments, call_id=tool_call.call_id)

    def resolve_filesystem_intent(
        self,
        tool_call: ToolCall,
        user_message: str,
        registered_tool_names: set[str] | None = None,
    ) -> ToolCall:
        """Correct only clear filesystem operation intent before argument resolution."""
        tokens = self._tokens(user_message)
        valid_tools = {
            "create_file", "create_directory", "read_file", "write_file", "delete_file",
            "rename_file", "move_file", "list_directory", "search_files", "change_directory",
        }
        if tool_call.name in valid_tools and not self._obviously_incompatible(tool_call.name, tokens):
            return self.prepare_tool_call(tool_call, user_message)
        if tool_call.name not in valid_tools and registered_tool_names is not None and tool_call.name in registered_tool_names:
            return tool_call
        lowered = self._lower_tokens(tokens)
        operation = next((token for token in lowered if token in {
            "create", "read", "write", "delete", "rename", "move", "list", "search", "change", "go",
        }), None)
        tool_name = {
            "create": "create_file",
            "read": "read_file",
            "write": "write_file",
            "delete": "delete_file",
            "rename": "rename_file",
            "move": "move_file",
            "list": "list_directory",
            "search": "search_files",
            "change": "change_directory",
            "go": "change_directory",
        }.get(operation)
        if tool_name is None:
            return self.prepare_tool_call(tool_call, user_message)
        return self.prepare_tool_call(
            ToolCall(name=tool_name, arguments=tool_call.arguments, call_id=tool_call.call_id),
            user_message,
        )

    @staticmethod
    def _obviously_incompatible(tool_name: str, tokens: list[str]) -> bool:
        lowered = ConversationState._lower_tokens(tokens)
        operation = next((token for token in lowered if token in {
            "create", "read", "write", "delete", "rename", "move", "list", "search", "change", "go",
        }), None)
        if tool_name == "list_directory" and operation in {"read", "write", "delete", "rename", "move"}:
            return True
        if operation == "create" and tool_name in {"create_file", "create_directory"}:
            wants_directory = any(token in {"folder", "directory"} for token in lowered)
            wants_file = "file" in lowered
            return (wants_directory and tool_name == "create_file") or (wants_file and tool_name == "create_directory")
        return False

    @staticmethod
    def _tokens(message: str) -> list[str]:
        try:
            tokens = shlex.split(message, posix=False)
        except ValueError:
            tokens = message.split()
        return [ConversationState._strip_matching_quotes(token.strip(".,!?;:")) for token in tokens]

    @staticmethod
    def _lower_tokens(tokens: list[str]) -> list[str]:
        return [token.lower() for token in tokens]

    @staticmethod
    def _strip_matching_quotes(token: str) -> str:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}:
            return token[1:-1]
        return token

    @staticmethod
    def _quoted_values(message: str) -> list[str]:
        values: list[str] = []
        current: list[str] = []
        quote: str | None = None
        for char in message:
            if quote is None and char in {'"', "'"}:
                quote = char
            elif quote == char:
                values.append("".join(current))
                current = []
                quote = None
            elif quote is not None:
                current.append(char)
        return values

    @staticmethod
    def _target_after(tokens: list[str], prepositions: set[str], *, skip_numeric_range: bool = False) -> str | None:
        lowered = [token.lower() for token in tokens]
        wanted = {item.lower() for item in prepositions}
        for index, token in enumerate(lowered):
            if token in wanted and index + 1 < len(tokens):
                if (skip_numeric_range and token == "to" and index > 0
                        and tokens[index - 1].isdecimal() and tokens[index + 1].isdecimal()):
                    continue
                target = tokens[index + 1:]
                while target and target[0].lower() in {"the", "file", "folder", "directory"}:
                    target.pop(0)
                if target:
                    return " ".join(target)
        return None

    @staticmethod
    def _is_bare_basename(value: Any) -> bool:
        if not isinstance(value, str) or not value or value in {"..", "."} or ".." in value:
            return False
        if any(separator in value for separator in ("\\", "/")):
            return False
        return not (len(value) >= 2 and value[1] == ":")

    @staticmethod
    def _mentions_recent_file(tokens: list[str]) -> bool:
        return (
            "created" in tokens and "file" in tokens
        ) or ("previous" in tokens and "file" in tokens)
