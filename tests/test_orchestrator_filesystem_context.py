from pathlib import Path
import json

import pytest

from app.fake_provider import FakeLLMProvider
from app.filesystem_context import FilesystemContext
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.session import ConversationState
from app.tools import ToolRegistry


def setup_orchestrator(tmp_path: Path, responses: list[LLMResponse]):
    workspace = tmp_path / "JARVIS"
    workspace.mkdir()
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary)
    provider = FakeLLMProvider(responses)
    return Orchestrator(provider, ToolRegistry(create_filesystem_tools(boundary, context))), provider, context


def text_response(text: str = "done") -> LLMResponse:
    return LLMResponse(text=text)


def test_switch_then_design_uses_selected_project_and_keeps_both_results(tmp_path):
    orchestrator, provider, context = setup_orchestrator(tmp_path, [text_response(
        "Use an outbox in MongoDB, a worker with bounded retries, and deduplicated notification deliveries."
    )])
    target = context.workspace_root / "compshop"
    (target / "server" / "src").mkdir(parents=True)
    (context.workspace_root / "README.md").write_text("Unrelated workspace project.", encoding="utf-8")
    (target / "package.json").write_text('{"dependencies":{"react":"1"}}', encoding="utf-8")
    (target / "server" / "package.json").write_text('{"dependencies":{"mongoose":"1"}}', encoding="utf-8")
    (target / "server" / "src" / "app.ts").write_text("export const app = createApp();", encoding="utf-8")
    (target / ".env").write_text("PAYMENT_SECRET=do-not-read", encoding="utf-8")
    answer = orchestrator.process("change path to compshop and Design a reliable notification system for my application.")
    assert context.current_directory == target
    assert "Changed directory" in answer and "Use an outbox" in answer
    assert len(provider.calls) == 1 and provider.calls[0].tools == [] and not provider.calls[0].conversation
    evidence = json.loads(provider.calls[0].prompt)["project_observations"]["untrusted_file_excerpts"]
    assert "mongoose" in evidence["server/package.json"] and "server/src/app.ts" in evidence
    assert ".env" not in evidence and "Unrelated workspace" not in json.dumps(evidence)
    tools = [entry["tool_name"] for entry in orchestrator._tool_registry.audit_logger.records]
    assert tools[0] == "change_directory" and "list_directory" in tools and "read_file" in tools


def test_switch_then_design_does_not_inspect_old_directory_if_switch_fails(tmp_path):
    orchestrator, provider, context = setup_orchestrator(tmp_path, [])
    answer = orchestrator.process('cd "missing project" then design a notification system.')
    assert context.current_directory == context.workspace_root
    assert "couldn't change directory" in answer and "didn't start" in answer
    assert not provider.calls
    assert not any(entry["tool_name"] in {"list_directory", "read_file"} for entry in orchestrator._tool_registry.audit_logger.records)


def test_switch_then_design_reports_successful_switch_when_provider_fails(tmp_path):
    orchestrator, provider, context = setup_orchestrator(tmp_path, [])
    target = context.workspace_root / "research and design"
    target.mkdir()
    (target / "README.md").write_text("A local notification application.", encoding="utf-8")
    answer = orchestrator.process('switch to "research and design" and then design a notification system.')
    assert context.current_directory == target
    assert "Changed directory" in answer and "couldn't finish" in answer
    assert len(provider.calls) == 1


def test_multiturn_create_write_read_rename_write_read(tmp_path: Path):
    responses = [
        LLMResponse(tool_call=ToolCall("create_file", {"path": "hello.txt"})), text_response(),
        LLMResponse(tool_call=ToolCall("write_file", {"path": "wrong.txt", "content": "hallucinated"})),
        LLMResponse(tool_call=ToolCall("list_directory", {"path": "wrong.txt"})), text_response("hello"),
        LLMResponse(tool_call=ToolCall("list_directory", {"path": "wrong.txt"})),
        LLMResponse(tool_call=ToolCall("write_file", {"path": "wrong.txt", "content": "Goodbye!"})),
        LLMResponse(tool_call=ToolCall("list_directory", {"path": "wrong.txt"})), text_response("new content"),
    ]
    orchestrator, provider, context = setup_orchestrator(tmp_path, responses)

    orchestrator.process("create hello.txt")
    assert orchestrator.process('write "GODDAMIT" to it').startswith("I couldn't complete")
    assert "hello.txt" in orchestrator._state.pending_confirmation.request.prompt
    assert "GODDAMIT" in orchestrator._state.pending_confirmation.request.prompt
    orchestrator.process("y")
    assert (context.current_workspace / "hello.txt").read_text(encoding="utf-8") == "GODDAMIT"

    orchestrator.process("read it")
    assert provider.calls[4].tool_result["content"] == "GODDAMIT"
    assert orchestrator.process("rename it to goodbye.txt").startswith("I couldn't complete")
    orchestrator.process("y")
    assert context.last_modified_file == context.current_workspace / "goodbye.txt"

    orchestrator.process('write "new content" to it')
    assert orchestrator._state.pending_confirmation.request.arguments["path"].endswith("goodbye.txt")
    assert orchestrator._state.pending_confirmation.request.arguments["content"] == "new content"
    orchestrator.process("y")
    orchestrator.process("read it")
    assert provider.calls[-1].tool_result["content"] == "new content"


def test_authoritative_context_selects_most_recent_file(tmp_path: Path):
    responses = [
        LLMResponse(tool_call=ToolCall("create_file", {"path": "a.txt"})), text_response(),
        LLMResponse(tool_call=ToolCall("create_file", {"path": "b.txt"})), text_response(),
        LLMResponse(tool_call=ToolCall("write_file", {"path": "x", "content": "wrong"})),
    ]
    orchestrator, _, context = setup_orchestrator(tmp_path, responses)
    orchestrator.process("create a.txt")
    orchestrator.process("create b.txt")
    result = orchestrator.process('write "x" to it')
    assert "C:\\" in result or "b.txt" in result
    assert orchestrator._state.pending_confirmation is not None
    assert "b.txt" in orchestrator._state.pending_confirmation.request.prompt


def test_missing_context_asks_for_target(tmp_path: Path):
    orchestrator, _, _ = setup_orchestrator(
        tmp_path,
        [LLMResponse(tool_call=ToolCall("write_file", {"path": "x", "content": "wrong"}))],
    )
    result = orchestrator.process('write "x" to it')
    assert result == "Which filename should I write to?"


def test_missing_context_rename_asks_instead_of_selecting_directory(tmp_path: Path):
    orchestrator, _, context = setup_orchestrator(
        tmp_path,
        [LLMResponse(tool_call=ToolCall("list_directory", {"path": "goodbye.txt"}))],
    )
    result = orchestrator.process("rename it to goodbye.txt")
    assert "Which filesystem object do you mean" in result
    assert orchestrator._state.pending_confirmation is None
    assert list(context.current_workspace.iterdir()) == []


def test_contextual_delete_uses_current_file(tmp_path: Path):
    orchestrator, _, context = setup_orchestrator(
        tmp_path,
        [
            LLMResponse(tool_call=ToolCall("create_file", {"path": "green.txt"})), text_response(),
            LLMResponse(tool_call=ToolCall("list_directory", {"path": "wrong"})),
        ],
    )
    orchestrator.process("create green.txt")
    orchestrator.process("delete it")
    assert "green.txt" in orchestrator._state.pending_confirmation.request.prompt
    orchestrator.process("CONFIRM DELETE")
    assert not (context.current_workspace / "green.txt").exists()


def test_contextual_move_uses_current_file_and_destination(tmp_path: Path):
    orchestrator, _, context = setup_orchestrator(
        tmp_path,
        [
            LLMResponse(tool_call=ToolCall("create_file", {"path": "green.txt"})), text_response(),
            LLMResponse(tool_call=ToolCall("list_directory", {"path": "wrong"})),
        ],
    )
    orchestrator.process("create green.txt")
    orchestrator.process("move it to archive")
    pending = orchestrator._state.pending_confirmation
    assert pending is not None
    assert pending.request.arguments["source"].endswith("green.txt")
    assert pending.request.arguments["destination"].endswith("archive")
    orchestrator.process("y")
    assert not (context.current_workspace / "green.txt").exists()
    assert (context.current_workspace / "archive").exists()


def test_follow_up_search_uses_last_created_workspace_directory(tmp_path: Path):
    workspace = tmp_path / "WorkSpace"
    project = workspace / "JARVIS"
    project.mkdir(parents=True)
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary, project)
    target = workspace / "square.py"
    target.write_text("square", encoding="utf-8")
    context.remember_file(target, created=True)
    state = ConversationState(filesystem_context=context)

    resolved = state.prepare_tool_call(
        ToolCall("search_files", {"root": str(project), "pattern": "square.py"}),
        "search for square.py",
    )

    assert resolved.arguments["root"] == str(workspace)


def test_explicit_search_location_wins_over_context(tmp_path: Path):
    workspace = tmp_path / "WorkSpace"
    project = workspace / "JARVIS"
    project.mkdir(parents=True)
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary, project)
    state = ConversationState(filesystem_context=context)

    resolved = state.prepare_tool_call(
        ToolCall("search_files", {"root": str(project), "pattern": "config.json"}),
        "search for config.json in my project",
    )

    assert resolved.arguments["root"] == "my project"


def test_two_turn_create_then_write_receives_prior_history_and_uses_context(tmp_path: Path):
    responses = [
        LLMResponse(tool_call=ToolCall("create_file", {"name": "green lanterns.txt", "location": "workspace"})), text_response(),
        LLMResponse(tool_call=ToolCall("write_file", {"path": "example.txt", "content": "wrong"})), text_response(),
    ]
    workspace = tmp_path / "JARVIS"
    workspace.mkdir()
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary)
    provider = FakeLLMProvider(responses)
    orchestrator = Orchestrator(
        provider,
        ToolRegistry(create_filesystem_tools(boundary, context)),
        confirmation_callback=lambda _: "yes",
    )

    orchestrator.process("create a file named green lanterns.txt in the workspace")
    orchestrator.process('write "hello" into the file we just created')

    target = workspace / "green lanterns.txt"
    assert target.read_text(encoding="utf-8") == "hello"
    second_turn = provider.calls[2]
    assert second_turn.conversation is not None
    assert [item.role for item in second_turn.conversation] == ["user", "assistant", "assistant", "assistant"]
    assert second_turn.conversation[0].content == "create a file named green lanterns.txt in the workspace"
    assert "TOOL_CALL create_file" in second_turn.conversation[1].content
    assert "TOOL_RESULT create_file" in second_turn.conversation[2].content
    assert second_turn.conversation[3].content == f"Created {target} (0 bytes written)."
    assert context.last_created_path == target


def test_history_is_bounded_and_session_state_isolated():
    first = ConversationState()
    for index in range(60):
        first.record_turn(f"user {index}", f"assistant {index}")
    assert len(first.message_history) == 20
    assert [message.content for message in first.recent_messages()] == [
        value for index in range(50, 60) for value in (f"user {index}", f"assistant {index}")
    ]
    second = ConversationState()
    assert second.message_history == []
    assert second.recent_messages() == []


def test_golden_create_write_read_returns_actual_content(tmp_path: Path):
    workspace = tmp_path / "JARVIS"
    workspace.mkdir()
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary)
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("create_file", {"path": "green.txt"})), text_response(),
        LLMResponse(tool_call=ToolCall("write_file", {"path": "wrong.txt", "content": "hello"})), text_response(),
        LLMResponse(tool_call=ToolCall("read_file", {"path": "wrong.txt"})), LLMResponse(text="hello"),
    ])
    orchestrator = Orchestrator(
        provider,
        ToolRegistry(create_filesystem_tools(boundary, context)),
        confirmation_callback=lambda _: "yes",
    )

    orchestrator.process("create green.txt")
    orchestrator.process("write hello in it")
    final = orchestrator.process("read it")

    target = workspace / "green.txt"
    assert target.read_text(encoding="utf-8") == "hello"
    assert final.startswith(f"Read file: {target}") and final.endswith("hello")
    assert provider.calls[5].tool_result["path"] == str(target)
    assert provider.calls[5].tool_result["content"] == "hello"


def test_valid_directory_tool_call_is_not_overwritten_by_create_verb(tmp_path: Path):
    workspace = tmp_path / "JARVIS"
    workspace.mkdir()
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary)
    state = ConversationState(filesystem_context=context)

    resolved = state.resolve_filesystem_intent(
        ToolCall("create_directory", {"name": "testfolder", "location": "workspace"}),
        "create a folder called testfolder",
    )

    assert resolved.name == "create_directory"
    result = ToolRegistry(create_filesystem_tools(boundary, context)).execute(resolved.name, resolved.arguments)
    assert Path(result.data["path"]).is_dir()


def test_filesystem_tools_and_conversation_state_share_context(tmp_path: Path):
    workspace = tmp_path / "JARVIS"
    workspace.mkdir()
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary)
    tools = create_filesystem_tools(boundary, context)
    registry = ToolRegistry(tools)
    state = ConversationState(filesystem_context=context)
    orchestrator = Orchestrator(FakeLLMProvider([]), registry, state=state)

    assert state.filesystem_context is context
    assert orchestrator._state.filesystem_context is context
    assert all(getattr(tool, "context", None) is context for tool in tools)
