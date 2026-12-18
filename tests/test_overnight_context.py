import pytest

from app.fake_provider import FakeLLMProvider
from app.filesystem_context import FilesystemContext
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.session import ConversationState, PendingClarification
from app.tools import ToolRegistry
from tests.test_youtube_direct_matchers import RecordingTool, VIDEO


@pytest.mark.parametrize("choice", ["play the first one", "1st one", "play 1"])
def test_search_binds_existing_youtube_choice_path(choice):
    calls = []
    provider = FakeLLMProvider([])
    registry = ToolRegistry([
        RecordingTool("youtube_search", calls, {"has_more": False, "videos": [{
            "video_id": VIDEO, "title": "Python tutorial", "channel_name": "Teacher",
            "published_at": None, "position": 1, "canonical_url": f"https://youtu.be/{VIDEO}", "description": "",
        }]}),
        RecordingTool("youtube_inspect", calls),
        RecordingTool("youtube_play", calls),
    ])
    agent = Orchestrator(provider, registry)
    agent.process("search youtube for python decorators tutorial")
    agent.process(choice)
    assert calls == ["youtube_search", "youtube_play"] and not provider.calls
    assert registry.audit_logger.records[-1]["tool_name"] == "youtube_play"


def test_empty_video_choices_do_not_search():
    calls = []
    provider = FakeLLMProvider([])
    agent = Orchestrator(provider, ToolRegistry([RecordingTool("youtube_play", calls)]))
    assert "no video list" in agent.process("play the first one")
    assert not calls and not provider.calls


def test_compound_cancel_does_not_search_or_call_model():
    calls = []
    provider = FakeLLMProvider([])
    state = ConversationState()
    state.pending_clarification = PendingClarification(
        "what do people think of it?", "youtube_perception", "youtube_perception", {},
        "__youtube_target", [], "request", state.conversation_id,
    )
    agent = Orchestrator(provider, ToolRegistry([RecordingTool("youtube_perception", calls)]), state=state)
    assert agent.process("cancel, never mind") == "Cancelled the pending request."
    assert state.pending_clarification is None and not calls and not provider.calls


def test_this_folder_uses_recent_directory_after_file_creation(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    boundary = FilesystemBoundary([tmp_path])
    context = FilesystemContext.create(tmp_path, boundary)
    context.remember_directory(folder)
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("create_file", {"path": str(folder / "test.txt")})),
        LLMResponse(text="Created"),
        LLMResponse(tool_call=ToolCall("list_directory", {"path": str(folder / "test.txt")})),
        LLMResponse(text="Listed"),
    ])
    agent = Orchestrator(provider, ToolRegistry(create_filesystem_tools(boundary, context)))
    agent.process("create test.txt")
    agent.process("list all contents in this folder")
    assert provider.calls[-1].tool_result["entries"] == ["test.txt"]
