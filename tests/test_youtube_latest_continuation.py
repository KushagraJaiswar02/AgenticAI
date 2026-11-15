from unittest.mock import Mock, patch

import pytest

from app.fake_provider import FakeLLMProvider
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.session import ConversationState
from app.tools import ToolExecutionResult, ToolRegistry
from app.youtube.state import YouTubeState
from app.youtube.tools import LatestTool, OpenChannelTool, PlayTool

CHANNEL = 'UC' + 'a' * 22
OTHER = 'UC' + 'b' * 22
VIDEO = 'abcdefghijk'


def agent(responses=()):
    state = ConversationState(youtube=YouTubeState())
    service = Mock()
    service.resolve.side_effect = [
        {'candidates': [{'number': 1, 'channel_id': CHANNEL, 'title': 'ComicVerse', 'handle': '@comicverse'},
                        {'number': 2, 'channel_id': OTHER, 'title': 'Other', 'handle': '@other'}]},
        {'channel_id': CHANNEL, 'title': 'ComicVerse', 'uploads': 'PLuploads'},
    ]
    service.latest.return_value = {'video_id': VIDEO, 'title': 'Latest title'}
    service.api.metadata.return_value = {VIDEO: {'video_id': VIDEO, 'title': 'Latest title', 'channel_name': 'ComicVerse', 'channel_id': CHANNEL, 'duration': 'PT1M'}}
    registry = ToolRegistry([OpenChannelTool(service, state.youtube), LatestTool(service, state.youtube), PlayTool(service, state.youtube)])
    provider = FakeLLMProvider(responses)
    return Orchestrator(provider, registry, state=state), service, state, provider


def test_selected_channel_continues_original_latest_video_request():
    jarvis, service, state, provider = agent([
        LLMResponse(tool_call=ToolCall("youtube_open_channel", {"handle_or_name": "comicverse"})),
    ])
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Launched'})) as launch, \
         patch('app.media_session.verify_launch') as verify:
        verify.return_value.outcome = 'unavailable'
        verify.return_value.reason = 'no session'
        verify.return_value.checks = {}
        first = jarvis.process("can you play comicverse's latest video for me?")
        assert '1. ComicVerse' in first and state.pending_clarification is not None
        assert not launch.called and service.latest.call_count == 0
        answer = jarvis.process('1st one')
    assert service.resolve.call_args_list[0].args == ('comicverse',)
    assert service.resolve.call_args_list[1].args == (CHANNEL,)
    service.latest.assert_called_once_with('PLuploads')
    assert launch.call_count == 1 and f'v={VIDEO}' in launch.call_args.args[0]
    assert 'Launched' in answer and state.pending_clarification is None and len(provider.calls) == 1


def test_current_channel_latest_is_fetched_before_playing_despite_typo():
    jarvis, service, state, provider = agent()
    state.youtube.set_channel(CHANNEL, 'ComicVerse', 'PLuploads')
    state.youtube.last_videos = [('zzzzzzzzzzz', 'stale video')]
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Launched'})) as launch, \
         patch('app.media_session.verify_launch') as verify:
        verify.return_value.outcome = 'unavailable'
        verify.return_value.reason = 'no session'
        verify.return_value.checks = {}
        jarvis.process('play there latest video')
    service.latest.assert_called_once_with('PLuploads')
    assert f'v={VIDEO}' in launch.call_args.args[0] and not provider.calls


def test_latest_lookup_failure_never_plays_a_stale_video():
    from app.youtube_api import YouTubeError
    jarvis, service, state, _ = agent()
    state.youtube.set_channel(CHANNEL, 'ComicVerse', 'PLuploads')
    state.youtube.last_videos = [('zzzzzzzzzzz', 'stale video')]
    service.latest.side_effect = YouTubeError('unavailable', 'Latest video unavailable')
    with patch('app.youtube.tools._open') as launch:
        answer = jarvis.process('play their latest video')
    assert 'Latest video unavailable' in answer
    launch.assert_not_called()


def test_unique_named_channel_resolves_and_plays_without_opening_channel():
    jarvis, service, state, provider = agent()
    state.youtube.set_channel(CHANNEL, "ComicVerse", "PLuploads")
    service.resolve.side_effect = None
    service.resolve.return_value = {'channel_id': CHANNEL, 'title': 'ComicVerse', 'uploads': 'PLuploads'}
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Launched'})) as launch, \
         patch('app.media_session.verify_launch') as verify:
        verify.return_value.outcome = 'unavailable'
        verify.return_value.reason = 'no session'
        verify.return_value.checks = {}
        jarvis.process("play comicverse's latest video")
    assert launch.call_count == 1 and f'v={VIDEO}' in launch.call_args.args[0]
    assert not provider.calls


def test_resolve_only_is_not_exposed_to_the_model():
    jarvis, _, _, _ = agent()
    definition = next(item for item in jarvis._provider_tool_definitions() if item.name == 'youtube_open_channel')
    assert 'resolve_only' not in definition.parameters['properties']
