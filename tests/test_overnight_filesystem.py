import pytest

from app.fake_provider import FakeLLMProvider
from app.filesystem_context import FilesystemContext
from app.filesystem_security import FilesystemBoundary, ProtectedFileError
from app.filesystem_tools import create_filesystem_tools
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.tools import ToolRegistry


def setup_agent(workspace, roots, responses):
    boundary = FilesystemBoundary(roots)
    context = FilesystemContext.create(workspace, boundary)
    registry = ToolRegistry(create_filesystem_tools(boundary, context))
    provider = FakeLLMProvider(responses)
    return Orchestrator(provider, registry), registry, context, provider


def test_pathless_project_list_defaults_to_current_directory(tmp_path):
    agent, _, _, provider = setup_agent(tmp_path, [tmp_path], [
        LLMResponse(tool_call=ToolCall("list_directory", {})), LLMResponse(text="Listed"),
    ])
    agent.process("list the files in this project")
    assert provider.calls[-1].tool_result["path"] == str(tmp_path)


def test_list_and_change_directory_respect_same_roots(tmp_path):
    workspace, allowed, outside = (tmp_path / x for x in ("workspace", "allowed", "outside"))
    for path in (workspace, allowed, outside):
        path.mkdir()
    agent, registry, context, _ = setup_agent(workspace, [workspace, allowed], [
        LLMResponse(tool_call=ToolCall("change_directory", {"path": str(outside)})),
        LLMResponse(tool_call=ToolCall("list_directory", {"path": str(outside)})),
    ])
    assert registry.execute("change_directory", {"path": str(allowed)}).success
    assert context.cwd == allowed
    assert registry.execute("list_directory", {"path": str(allowed)}).success
    for prompt in (f"go to {outside}", f"list {outside}"):
        assert agent.process(prompt) == "That path is outside the area I'm allowed to use."
    assert context.cwd == allowed


def test_change_directory_retries_bad_tail_and_reads_file(tmp_path):
    project = tmp_path / "JARVIS"
    project.mkdir()
    (project / "README.md").write_text("fixture text", encoding="utf-8")
    agent, _, context, provider = setup_agent(tmp_path, [tmp_path], [
        LLMResponse(tool_call=ToolCall("change_directory", {"location": "JARVIS and read the README.md file"})),
        LLMResponse(tool_call=ToolCall("change_directory", {"location": "JARVIS"})),
        LLMResponse(tool_call=ToolCall("read_file", {"path": "README.md"})),
        LLMResponse(text="Read it"),
    ])
    assert "fixture text" in agent.process("go to JARVIS and read the README.md file")
    assert "not an existing directory" in provider.calls[1].tool_result["error"]
    assert context.cwd == project


def test_duplicate_change_directory_reports_first_result(tmp_path):
    agent, _, _, _ = setup_agent(tmp_path, [tmp_path], [
        LLMResponse(tool_call=ToolCall("change_directory", {"location": "workspace"}, "first")),
        LLMResponse(tool_call=ToolCall("change_directory", {"location": "workspace"}, "second")),
    ])
    assert agent.process("change path to workspace") == f"Changed directory to {tmp_path}."


@pytest.mark.parametrize("name", [".env", ".env.local", "private.key", "client_credentials.json", "audit.log", "jarvis_metrics.jsonl"])
def test_protected_files_refused_before_read_or_write_confirmation(tmp_path, name):
    agent, registry, _, _ = setup_agent(tmp_path, [tmp_path], [
        LLMResponse(tool_call=ToolCall("read_file", {"path": name})),
    ])
    target = tmp_path / name
    target.write_bytes(b"synthetic fixture")
    assert agent.process(f"read {name}") == "That file is protected and cannot be read or written."
    with pytest.raises(ProtectedFileError):
        registry.execute("write_file", {"path": name, "content": "changed"})
    assert target.stat().st_size == len(b"synthetic fixture")


def test_multiline_write_reply_uses_file_size(tmp_path):
    agent, _, _, _ = setup_agent(tmp_path, [tmp_path], [
        LLMResponse(tool_call=ToolCall("write_file", {"path": "notes.txt", "content": "one\ntwo\n"})),
    ])
    assert "Proceed?" in agent.process("write the text into notes.txt")
    target = tmp_path / "notes.txt"
    reply = agent.process("yes")
    assert reply == f"Wrote {target.stat().st_size} bytes to {target}."
