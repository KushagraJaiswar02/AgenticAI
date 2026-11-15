import json
from unittest.mock import Mock, patch

import httpx
import pytest

from app.fake_provider import FakeLLMProvider
from app.llm import LLMResponse, ToolCall
from app.media_session import LaunchVerification
from app.orchestrator import Orchestrator
from app.session import ConversationState
from app.tools import ToolExecutionResult, ToolRegistry
from app.youtube.discover import DiscoverTool
from app.youtube.tools import PlayTool
from app.youtube_api import YouTubeAPI


@pytest.mark.parametrize("label", ["match", "no-match"])
def test_play_search_uses_original_request_and_checks_before_launch(label, caplog):
    identifier = "abcdefghijk"
    query = "2031 Lex Fridman with Linus"
    prompt = f"play the episode {query}"

    def handle(request):
        assert request.url.params["q"] == query
        return httpx.Response(200, json={"items": [
            {"id": {"videoId": identifier}, "snippet": {"title": "Closest episode", "channelTitle": "Channel"}},
        ]})

    api = YouTubeAPI("fixture-key", transport=httpx.MockTransport(handle))
    service = Mock()
    service.api.search = api.search
    service.api.metadata.return_value = {
        identifier: {"video_id": identifier, "title": "Closest episode", "channel_name": "Channel"},
    }
    state = ConversationState()
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("youtube_play", {"kind": "video", "ref": query})),
        LLMResponse(text=json.dumps({identifier: label})),
        LLMResponse(text='{"remaining": ""}'),
    ])
    orchestrator = Orchestrator(provider, ToolRegistry([PlayTool(service, state.youtube)]), state=state)
    with caplog.at_level("INFO"), patch("app.youtube.tools._open", return_value=ToolExecutionResult(True, {})) as launch, \
            patch("app.media_session.verify_launch", return_value=LaunchVerification("verified", "fixture")):
        reply = orchestrator.process(prompt)
        assert json.loads(provider.calls[1].prompt)["request"] == prompt
        assert provider.calls[1].tools == []
        assert f'search query="{query}"' in caplog.text
        assert f"candidate id={identifier} label={label}" in caplog.text
        assert "fixture-key" not in caplog.text
        if label == "no-match":
            assert reply == "I couldn't find that. Closest result: Closest episode. Want me to play it?"
            launch.assert_not_called()
            orchestrator.process("yes")
            launch.assert_called_once()
        else:
            assert reply == "Launched and playing: Closest episode."
            launch.assert_called_once()


@pytest.mark.parametrize("items", [[], [{"id": {"videoId": "abcdefghijk"}, "snippet": {"title": "Short"}}]])
def test_empty_or_all_filtered_discovery_is_not_cached(items):
    searches = []

    def handle(request):
        if request.url.path.endswith("/search"):
            searches.append(request.url.params["q"])
            return httpx.Response(200, json={"items": items})
        return httpx.Response(200, json={"items": [{"id": "abcdefghijk", "contentDetails": {"duration": "PT1M"}}]})

    tool = DiscoverTool(YouTubeAPI("fixture-key", transport=httpx.MockTransport(handle)))
    for _ in range(2):
        result = tool.call({"query": "system design"})
        assert result.success and not result.data["cache_hit"] and not result.data["videos"]
    assert searches == ["system design tutorial", "system design tutorial"]
