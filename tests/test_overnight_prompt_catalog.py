import pytest

from app.browser_tools import PageContentInput
from app.fake_provider import FakeLLMProvider
from app.filesystem_tools import ListDirectoryInput
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.session import ConversationState
from app.tools import ToolRegistry
from tests.test_youtube_direct_matchers import RecordingTool, VIDEO


@pytest.mark.parametrize("prompt, name, arguments", [
    ("when was youtube built", None, {}),
    ("who is the ceo of youtube", None, {}),
    ("what time is it", "time", {}),
    ("list the files in this folder", "list_directory", {}),
    ("search the web for python docs", "search_web", {"query": "python docs"}),
    ("pause it", "youtube_pause", {}),
    ("weather in Indore", "weather", {"location": "Indore"}),
    ("i play gta 6", None, {}),
])
def test_prompt_cases_dispatch_only_expected_tool_with_fake_selection(prompt, name, arguments):
    calls = []
    state = ConversationState()
    state.youtube.references.set_focus("youtube_video", VIDEO, "Fixture video", {})
    registry = ToolRegistry([
        RecordingTool(tool_name, calls)
        for tool_name in ("time", "list_directory", "search_web", "youtube_pause", "youtube_play", "weather")
    ])
    responses = [LLMResponse(text="Fixture reply")]
    if name and name != "youtube_pause":
        responses.insert(0, LLMResponse(tool_call=ToolCall(name, arguments)))
    provider = FakeLLMProvider(responses)
    Orchestrator(provider, registry, state=state).process(prompt)
    assert calls == ([name] if name else [])
    if name == "youtube_pause":
        assert not provider.calls


def test_catalog_omits_defaults_but_runtime_models_keep_them():
    from app.filesystem_security import FilesystemBoundary
    from app.filesystem_tools import ListDirectoryTool
    from pathlib import Path

    registry = ToolRegistry([ListDirectoryTool(FilesystemBoundary([Path.cwd()]))])
    assert "default" not in registry.definitions()[0].parameters["properties"]["path"]
    assert ListDirectoryInput().path == "current directory"
    assert not PageContentInput().continue_research
