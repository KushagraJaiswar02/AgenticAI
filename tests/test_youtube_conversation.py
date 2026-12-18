import json
from unittest.mock import Mock, patch
import pytest
from app.youtube.state import YouTubeState
from app.youtube.service import YouTubeService
from app.youtube.tools import LatestTool, PlaylistsTool, OpenChannelTool, PlayTool
from app.youtube.launcher import channel_url, video_url, launch

CID = 'UC' + 'a' * 22
VID = 'abcdefghijk'
PID = 'PLabcdef'


def setup():
    state = YouTubeState()
    state.set_channel(CID, 'Channel', PID)
    service = Mock()
    return state, service


def test_latest_and_playlists_store_order():
    state, service = setup()
    service.latest.return_value = {'video_id': VID, 'title': 'Video'}
    service.playlists.return_value = ([{'id': PID, 'title': 'List', 'video_count': 2}], None)
    assert LatestTool(service, state).call({}).success
    assert PlaylistsTool(service, state).call({}).success
    assert state.last_videos == [(VID, 'Video')]
    assert state.last_playlists == [(PID, 'List')]


def test_stale_and_new_channel():
    state, service = setup()
    state.last_videos = [(VID, 'old')]
    state.turn = 11
    assert not LatestTool(service, state).call({}).success
    state.set_channel(CID, 'new', PID)
    assert not state.last_videos


def test_ambiguous_channel_does_not_open():
    state, service = setup()
    service.resolve.return_value = {'candidates': [{'channel_id': CID}], 'message': 'Choose'}
    with patch('app.youtube.tools._open') as opening:
        assert OpenChannelTool(service, state).call({'handle_or_name': 'name'}).success
        opening.assert_not_called()


def test_play_references():
    state, service = setup()
    state.last_videos = [(VID, 'video')]
    state.last_playlists = [(PID, 'list'), ('PLsecond', 'second')]
    service.first_video.return_value = VID
    with patch('app.youtube.tools._open') as opening:
        PlayTool(service, state).call({'kind': 'playlist', 'ref': '2'})
        service.first_video.assert_called_once_with('PLsecond')
        PlayTool(service, state).call({'kind': 'video', 'ref': 'latest'})
        assert opening.call_count == 2


def test_named_song_searches_then_opens_verified_result():
    from app.tools import ToolExecutionResult
    state, service = setup()
    service.api.search.return_value = {'videos': [{'video_id': VID, 'title': 'Mahabharat opening song'}]}
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})) as opening:
        result = PlayTool(service, state).call({'kind': 'video', 'ref': 'old mahabharat opening song'})
    service.api.search.assert_called_once_with('old mahabharat opening song', limit=5)
    assert result.success and result.data['title'] == 'Mahabharat opening song'
    assert opening.call_args.args[0] == video_url(VID)


@pytest.mark.parametrize('outcome,should_bind', [('verified', True), ('unavailable', False)])
def test_open_binds_only_after_verified_playback(outcome, should_bind):
    from app.tools import ToolExecutionResult
    from app.media_session import LaunchVerification
    state, service = setup()
    service.api.search.return_value = {'videos': [{'video_id': VID, 'title': 'Song', 'channel_name': 'Channel', 'channel_id': 'UC1'}]}
    service.api.metadata.return_value = {VID: {'video_id': VID, 'title': 'Song', 'channel_name': 'Channel', 'channel_id': 'UC1', 'duration': 'PT1M'}}
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})), \
         patch('app.media_session.capture_sessions', return_value=[]), \
         patch('app.media_session.verify_launch', return_value=LaunchVerification(outcome, 'test', 'one', outcome == 'verified', {})), \
         patch('app.media_session.configured_app_id', return_value='app-id'):
        result = PlayTool(service, state).call({'kind': 'video', 'ref': 'song title'})
    assert bool(state.references.slots.get('youtube_video')) is should_bind
    assert ('Launched and playing:' in result.data['message']) is should_bind
    if not should_bind:
        assert "couldn't confirm" in result.data['message']


def test_named_song_no_results_never_opens():
    state, service = setup()
    service.api.search.return_value = {'videos': []}
    with patch('app.youtube.tools._open') as opening:
        result = PlayTool(service, state).call({'kind': 'video', 'ref': 'no such song'})
    assert not result.success and 'No YouTube videos found' in result.error
    opening.assert_not_called()


def test_named_song_invalid_search_result_never_opens():
    state, service = setup()
    service.api.search.return_value = {'videos': [{'video_id': 'invalid', 'title': 'bad'}]}
    with patch('app.youtube.tools._open') as opening:
        result = PlayTool(service, state).call({'kind': 'video', 'ref': 'a song'})
    assert not result.success and 'invalid video ID' in result.error
    opening.assert_not_called()


def test_original_song_request_plays_search_result_without_second_tool_enabled_model_call():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import ToolExecutionResult, ToolRegistry
    state = ConversationState()
    service = Mock()
    service.api.search.return_value = {'videos': [{'video_id': VID, 'title': 'Mahabharat title song'}]}
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall('youtube_play', {'kind': 'video', 'ref': 'old mahabharat opening song'})),
        LLMResponse(text=json.dumps({VID: 'match'})),
        LLMResponse(text='{"remaining": ""}'),
    ])
    agent = Orchestrator(provider, ToolRegistry([PlayTool(service, state.youtube)]), state=state)
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened in YouTube app window'})) as opening:
        answer = agent.process('can you play old mahabharat opening song for me?')
    assert 'Mahabharat title song' in answer and len(provider.calls) == 3
    assert provider.calls[0].tools and all(call.tools == [] for call in provider.calls[1:])
    assert opening.call_args.args[0] == video_url(VID)


@pytest.mark.parametrize('value', ['--flag', 'javascript:foo', 'file:///x', 'abc def', 'https://evil.com/'])
def test_invalid_ids(value):
    with pytest.raises(ValueError):
        video_url(value)
    with pytest.raises(ValueError):
        channel_url(value)


def test_launcher_argv():
    with patch('app.youtube.launcher.os.path.isfile', return_value=True), patch('app.youtube.launcher.subprocess.Popen') as popen:
        launch(video_url(VID), 'app')
        args, kwargs = popen.call_args
        assert args[0][1] == '--app=https://www.youtube.com/watch?v=' + VID
        assert len(args[0]) == 2
        assert kwargs['shell'] is False


def test_latest_never_searches():
    api = Mock()
    api.metadata.return_value = {VID: {'title': 'v', 'duration': 'PT30S'}}
    service = YouTubeService(api)
    service.get = Mock(return_value=Mock(items=[{'contentDetails': {'videoId': VID}}]))
    assert service.latest(PID)['looks_like_short'] is True
    assert [c.args[0] for c in service.get.call_args_list] == ['playlistItems']


def test_multiturn_native_flow_and_no_browser_calls():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import ToolRegistry, ToolExecutionResult
    state = ConversationState()
    service = Mock()
    service.resolve.return_value = {'channel_id': CID, 'title': 'Channel', 'uploads': PID}
    service.latest.return_value = {'video_id': VID, 'title': 'Video'}
    service.playlists.return_value = ([{'id': PID, 'title': 'List', 'video_count': 1}], None)
    service.first_video.return_value = VID
    calls = [('youtube_open_channel', {'handle_or_name': '@channel'}), ('youtube_channel_latest_video', {}), ('youtube_list_playlists', {}), ('youtube_play', {'kind': 'playlist', 'ref': 'that playlist'})]
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall(name, args)) for name, args in calls]
                               + [LLMResponse(text='{"remaining": ""}')])
    registry = ToolRegistry([OpenChannelTool(service, state.youtube), LatestTool(service, state.youtube), PlaylistsTool(service, state.youtube), PlayTool(service, state.youtube)])
    agent = Orchestrator(provider, registry, state=state)
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        for prompt in ['open xyz channel', 'tell me about their latest video', 'what playlists does it have', 'play that playlist']:
            assert agent.process(prompt)
    assert service.first_video.call_args.args == (PID,)
    assert len(provider.calls) == 5 and all(call.tool_call is None for call in provider.calls)
    assert provider.calls[-1].tools == []


def test_plain_name_search_cost_and_ambiguity(caplog):
    import httpx
    from app.youtube_api import YouTubeAPI
    def handler(request):
        if request.url.path.endswith('/search'):
            assert request.url.params['type'] == 'channel'
            return httpx.Response(200, json={'items': [
                {'snippet': {'channelId': CID, 'title': 'One'}},
                {'snippet': {'channelId': 'UC' + 'b' * 22, 'title': 'Two'}}]})
        assert request.url.path.endswith('/channels')
        return httpx.Response(200, json={'items': [
            {'id': CID, 'snippet': {'title': 'One', 'customUrl': '@one'}, 'statistics': {'subscriberCount': '123'}},
            {'id': 'UC' + 'b' * 22, 'snippet': {'title': 'Two'}, 'statistics': {}}]})
    service = YouTubeService(YouTubeAPI('test-key', transport=httpx.MockTransport(handler)))
    with caplog.at_level('INFO', logger='jarvis.youtube'):
        result = service.resolve('Some channel')
    assert len(result['candidates']) == 2
    assert 'estimated quota units: 100' in caplog.text
    assert 'estimated quota units: 1' in caplog.text
    assert result['candidates'][0]['handle'] == '@one'
    assert result['candidates'][0]['subscribers'] == 123
    assert 'test-key' not in caplog.text


def test_second_one_ordinal_and_untrusted_url():
    state, service = setup()
    state.last_playlists = [(PID, 'first'), ('PLsecond', 'second')]
    service.first_video.return_value = VID
    with patch('app.youtube.tools._open', return_value=Mock(success=True)):
        assert PlayTool(service, state).call({'kind': 'playlist', 'ref': 'second one'}).success
    service.first_video.assert_called_once_with('PLsecond')
    with pytest.raises(ValueError):
        launch('https://www.youtube.com/watch?v=abcdefghijk&list=--flag', 'app')


def test_pagination_shows_ten_and_replaces_visible_indexes():
    state, service = setup()
    items = [{'id': f'PL{i:03}', 'title': f'List {i}', 'video_count': i} for i in range(23)]
    service.playlists.return_value = (items, 'next-token')
    tool = PlaylistsTool(service, state)
    first = tool.call({})
    assert len(first.data['playlists']) == 10
    assert first.data['has_more'] and 'more matches available' in first.data['message']
    second = tool.call({'next_page': True})
    assert second.data['playlists'][0]['id'] == 'PL010'
    assert state.last_playlists[0][0] == 'PL010'
    assert len(second.data['playlists']) == 10


def test_full_registry_native_youtube_call_and_browser_proposal(tmp_path):
    from app.browser_context import BrowserContext
    from app.browser_tools import create_browser_tools
    from app.fake_provider import FakeLLMProvider
    from app.filesystem_context import FilesystemContext
    from app.filesystem_security import FilesystemBoundary
    from app.filesystem_tools import create_filesystem_tools
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import (ToolRegistry, ToolExecutionResult, WeatherTool, TimeTool, DateTool,
                           CalculatorTool, SystemInfoTool, OpenApplicationTool)
    from app.youtube_tools import create_youtube_tools
    boundary = FilesystemBoundary([str(tmp_path)])
    fs = FilesystemContext.create(str(tmp_path), boundary, str(tmp_path))
    browser = BrowserContext()
    state = ConversationState(filesystem_context=fs, browser_context=browser)
    service = Mock()
    service.resolve.return_value = {'channel_id': CID, 'title': 'Channel', 'uploads': PID}
    registry = ToolRegistry([WeatherTool(), TimeTool(), DateTool(), CalculatorTool(), SystemInfoTool(), OpenApplicationTool(),
                             *create_filesystem_tools(boundary, fs), *create_browser_tools(browser), *create_youtube_tools(None),
                             OpenChannelTool(service, state.youtube), LatestTool(service, state.youtube),
                             PlaylistsTool(service, state.youtube), PlayTool(service, state.youtube)])
    descriptions = {item.name: item.description for item in registry.definitions()}
    assert all(descriptions[name] for name in ('youtube_open_channel', 'youtube_channel_latest_video', 'youtube_list_playlists', 'youtube_play'))
    assert {'open_browser', 'search_web', 'open_url'} <= set(descriptions)
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('youtube_open_channel', {'handle_or_name': '@channel'})), LLMResponse(text='Opened')])
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        assert Orchestrator(provider, registry, state=state).process('open xyz channel') == 'Opened'
    assert not any(item['tool_name'] in {'search_web', 'open_browser', 'open_url', 'browser_research'} for item in registry.audit_logger.records)
    # Characterize the unavoidable limitation: a provider can choose a browser tool.
    registry.audit_logger.records.clear()
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('open_browser', {})), LLMResponse(text='Opened')])
    with patch.object(browser, 'open_browser', return_value={'status': 'opened', 'browser': 'brave'}):
        Orchestrator(provider, registry, state=state).process('open xyz channel')
    assert any(item.get('tool_name') == 'open_browser' for item in registry.audit_logger.records)


def test_missing_and_empty_resources_and_launch_errors():
    from app.youtube_api import YouTubeError
    from app.youtube.tools import _open
    state, service = setup()
    service.latest.side_effect = YouTubeError('quota_exhausted', 'YouTube API quota exhausted')
    result = LatestTool(service, state).call({})
    assert not result.success and 'quota' in result.error
    service.playlists.return_value = ([], None)
    assert 'no matching playlists' in PlaylistsTool(service, state).call({}).data['message'].lower()
    service.resolve.side_effect = YouTubeError('not_found', 'Channel not found')
    assert 'not found' in OpenChannelTool(service, state).call({'handle_or_name': '@missing'}).error
    with patch('app.youtube.launcher.os.path.isfile', return_value=False):
        assert 'Chrome' in _open(video_url(VID), 'app', tool_name='youtube_play').error
    with patch('app.youtube.launcher.os.path.isfile', return_value=True), patch('app.youtube.launcher.subprocess.Popen', side_effect=OSError('failed')):
        assert not _open(video_url(VID), 'app', tool_name='youtube_play').success
    service.first_video.side_effect = YouTubeError('no_videos', 'Playlist has no videos')
    assert 'no videos' in PlayTool(service, state).call({'kind': 'playlist', 'ref': PID}).error


def test_handle_first_and_missing_handle_search_fallback(caplog):
    import httpx
    from app.youtube_api import YouTubeAPI
    from app.youtube.service import YouTubeService
    seen = []
    def handler(request):
        seen.append((request.url.path.split('/')[-1], dict(request.url.params)))
        if request.url.params.get('forHandle') == '@found':
            return httpx.Response(200, json={'items': [{'id': CID, 'snippet': {'title': 'Found'}, 'contentDetails': {'relatedPlaylists': {'uploads': PID}}}]})
        if request.url.params.get('forHandle'):
            return httpx.Response(200, json={'items': []})
        if request.url.path.endswith('/search'):
            return httpx.Response(200, json={'items': [{'snippet': {'channelId': CID}}]})
        return httpx.Response(200, json={'items': [{'id': CID, 'snippet': {'title': 'Found'}, 'contentDetails': {'relatedPlaylists': {'uploads': PID}}}]})
    service = YouTubeService(YouTubeAPI('key', transport=httpx.MockTransport(handler)))
    with caplog.at_level('INFO', logger='jarvis.youtube'):
        assert service.resolve('found')['channel_id'] == CID
    assert [name for name, _ in seen] == ['channels']
    assert 'estimated quota units: 1' in caplog.text
    seen.clear()
    assert service.resolve('missing')['channel_id'] == CID
    assert [name for name, _ in seen] == ['channels', 'search', 'channels']


@pytest.mark.parametrize('body', [
    {'kind': 'youtube#channelListResponse', 'pageInfo': {'totalResults': 0, 'resultsPerPage': 5}},
    {'items': []},
])
def test_explicit_missing_handle_is_not_found(body):
    import httpx
    from app.youtube_api import YouTubeAPI
    requests = []
    def handler(request):
        requests.append(request.url.path)
        return httpx.Response(200, json=body)
    service = YouTubeService(YouTubeAPI('key', transport=httpx.MockTransport(handler)))
    result = OpenChannelTool(service, YouTubeState()).call({'handle_or_name': '@not-a-real-channel'})
    assert not result.success
    assert result.error == 'Channel not found: @not-a-real-channel'
    assert requests == ['/youtube/v3/channels']


@pytest.mark.parametrize('body', [{'pageInfo': {}}, {'pageInfo': {'totalResults': 0}}])
def test_malformed_handle_response_stays_invalid(body):
    import httpx
    from app.youtube_api import YouTubeAPI
    api = YouTubeAPI('key', transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)))
    result = OpenChannelTool(YouTubeService(api), YouTubeState()).call({'handle_or_name': '@bad-response'})
    assert not result.success and result.error == 'YouTube API returned invalid data'


def test_valid_handle_resolution_is_unchanged():
    import httpx
    from app.youtube_api import YouTubeAPI
    body = {'items': [{'id': CID, 'snippet': {'title': 'Found'}, 'contentDetails': {'relatedPlaylists': {'uploads': PID}}}]}
    api = YouTubeAPI('key', transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)))
    assert YouTubeService(api).resolve('@found')['channel_id'] == CID


@pytest.mark.parametrize(('ref', 'index'), [('1st one', 0), ('the second one', 1), (2, 1)])
def test_channel_candidate_followup(ref, index):
    from app.tools import ToolExecutionResult
    state, service = setup()
    second = 'UC' + 'b' * 22
    candidates = [{'channel_id': CID, 'title': 'First', 'handle': '@first'}, {'channel_id': second, 'title': 'Second', 'handle': '@second'}]
    service.resolve.side_effect = [{'candidates': candidates, 'message': 'Choose'}, {'channel_id': candidates[index]['channel_id'], 'title': 'chosen', 'uploads': PID}]
    tool = OpenChannelTool(service, state)
    assert tool.call({'handle_or_name': 'some channel'}).success
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        assert tool.call({'candidate_ref': ref}).success
    assert service.resolve.call_args.args == (candidates[index]['channel_id'],)
    assert not state.last_channel_candidates


def test_channel_candidate_expired_out_of_range_and_id():
    from app.tools import ToolExecutionResult
    state, service = setup()
    state.last_channel_candidates = [(CID, 'First', '@first')]
    tool = OpenChannelTool(service, state)
    assert 'out of range' in tool.call({'candidate_ref': '2'}).error
    state.turn = 11
    assert 'stale' in tool.call({'candidate_ref': '1'}).error
    service.resolve.return_value = {'channel_id': CID, 'title': 'Channel', 'uploads': PID}
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        assert tool.call({'channel_id': CID}).success
    service.resolve.assert_called_once_with(CID)


def test_candidate_followup_context_and_completed_result_on_provider_failure():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import ToolRegistry, ToolExecutionResult
    state = ConversationState()
    service = Mock()
    service.resolve.return_value = {'candidates': [
        {'number': 1, 'channel_id': CID, 'title': 'First', 'handle': '@first', 'subscribers': 42},
        {'number': 2, 'channel_id': 'UC'+'b'*22, 'title': 'Second', 'handle': None, 'subscribers': None}], 'message': 'Choose'}
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('youtube_open_channel', {'handle_or_name': 'channel name'}))])
    agent = Orchestrator(provider, ToolRegistry([OpenChannelTool(service, state.youtube)]), state=state)
    output = agent.process('open channel name')
    assert 'First' in output and '@first' in output and '42' in output and 'Second' in output
    service.resolve.return_value = {'channel_id': CID, 'title': 'First', 'uploads': PID}
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        assert 'Opened' in agent.process('1st one')
    assert service.resolve.call_args.args == (CID,)
    assert len(provider.calls) == 1


def test_validation_logging_fields_without_values(caplog):
    import logging
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.tools import ToolRegistry
    state, service = setup()
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('youtube_open_channel', {'channel_id': 'private_invalid_value', 'open_in': 'secret_destination'})), LLMResponse(text='Corrected')])
    agent = Orchestrator(provider, ToolRegistry([OpenChannelTool(service, state)]))
    with caplog.at_level(logging.WARNING):
        agent.process('open a channel')
    assert 'Tool schema validation failed tool=youtube_open_channel' in caplog.text
    assert 'channel_id' in caplog.text and 'open_in' in caplog.text
    assert 'private_invalid_value' not in caplog.text and 'secret_destination' not in caplog.text


def test_playlist_query_uses_cache_and_preserves_displayed_indices():
    state, service = setup()
    service.playlists.return_value = ([{'id': 'PLone', 'title': 'Mortuary Assistant Part 1', 'video_count': 4}, {'id': 'PLtwo', 'title': 'Other game', 'video_count': 1}, {'id': 'PLthree', 'title': 'The MORTUARY ASSISTANT finale', 'video_count': 3}], None)
    tool = PlaylistsTool(service, state)
    result = tool.call({'query': 'mortuary assistant'})
    assert result.data['total_matches'] == 2
    assert [item['id'] for item in result.data['playlists']] == ['PLone', 'PLthree']
    assert state.last_playlists[1][0] == 'PLthree'
    tool.call({'query': 'other'})
    assert service.playlists.call_count == 1


def test_swapped_enums_give_allowed_values_and_received_types():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.tools import ToolRegistry
    state, service = setup()
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('youtube_play', {'kind': 'brave', 'open_in': 'playlist', 'ref': 2})), LLMResponse(text='Please clarify')])
    Orchestrator(provider, ToolRegistry([PlayTool(service, state)])).process('play a video on YouTube')
    payload = provider.calls[1].tool_result
    assert 'video' in payload['error'] and 'playlist' in payload['error']
    assert 'app' in payload['error'] and 'brave' in payload['error']
    assert all(i['received_type'] == 'str' for i in payload['issues'])
    assert 'received type' in payload['error']
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('youtube_play', {'target': 'brave', 'destination': 'playlist', 'ref': 2})), LLMResponse(text='Please clarify')])
    Orchestrator(provider, ToolRegistry([PlayTool(service, state)])).process('play a video on YouTube')
    message = provider.calls[1].tool_result['error']
    assert all(word in message for word in ('kind', 'open_in', 'video', 'playlist', 'app', 'brave'))


def test_three_calls_per_tool_per_turn():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.tools import ToolRegistry, TimeTool
    provider = FakeLLMProvider([*[LLMResponse(tool_call=ToolCall('time', {}, call_id=str(n))) for n in range(4)], LLMResponse(text='Finished')])
    assert Orchestrator(provider, ToolRegistry([TimeTool()])).process('time') == 'Finished'
    assert provider.calls[-1].tool_result['status'] == 'tool_call_limit'
    assert 'three times' in provider.calls[-1].tool_result['message']


def test_launch_audit_sanitized_and_failure(caplog):
    import logging
    from app.youtube.tools import _open
    with caplog.at_level(logging.INFO, logger='jarvis.youtube'):
        with patch('app.youtube.launcher.os.path.isfile', return_value=True), patch('app.youtube.launcher.subprocess.Popen'):
            assert _open(video_url(VID, PID), 'app', tool_name='youtube_play', video=True).success
        with patch('app.youtube.launcher.os.path.isfile', return_value=False):
            assert not _open(channel_url(CID), 'app', tool_name='youtube_open_channel').success
    assert 'tool=youtube_play open_in=app kind=playlist result=started' in caplog.text
    assert 'tool=youtube_open_channel open_in=app kind=channel result=failed' in caplog.text
    assert VID not in caplog.text and CID not in caplog.text and PID not in caplog.text


def test_malformed_gemini_text_never_returned():
    from app.gemini_provider import GeminiProvider
    from app.errors import InvalidProviderResponseError
    with pytest.raises(InvalidProviderResponseError):
        GeminiProvider._extract_textual_tool_call('TOOL_CALL default_api:youtube_play {destination:playlist,ref:2,target:brave}', [])


def test_playlist_service_reaches_ten_page_cap(caplog):
    import httpx, logging
    from app.youtube_api import YouTubeAPI, youtube_request_budget
    from app.youtube.service import YouTubeService
    calls = []
    def handler(request):
        calls.append(request)
        index = len(calls)
        return httpx.Response(200, json={'items': [{'id': f'PL{index:03}', 'snippet': {'title': f'List {index}'}, 'contentDetails': {'itemCount': index}}], 'nextPageToken': f'page{index}'})
    service = YouTubeService(YouTubeAPI('key', transport=httpx.MockTransport(handler)))
    with caplog.at_level(logging.INFO, logger='jarvis.youtube'), youtube_request_budget():
        items, token = service.playlists(CID)
    assert len(calls) == 10 and len(items) == 10 and token == 'page10'
    assert caplog.text.count('estimated quota units: 1') == 10


def test_plain_playlist_result_after_provider_failure():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse, ToolCall
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import ToolRegistry
    state = ConversationState()
    state.youtube.set_channel(CID, 'Channel', PID)
    service = Mock()
    service.playlists.return_value = ([{'id': PID, 'title': 'Mortuary Assistant', 'video_count': 1}], None)
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('youtube_list_playlists', {'query': 'mortuary'}))])
    result = Orchestrator(provider, ToolRegistry([PlaylistsTool(service, state.youtube)]), state=state).process('find mortuary playlist')
    assert 'Mortuary Assistant' in result and '1 matches' in result
    assert '"playlists"' not in result and 'PLabcdef' not in result


def test_query_next_page_preserves_filter():
    state, service = setup()
    items = [{'id': f'PL{i:03}', 'title': f'Mortuary {i}', 'video_count': 1} for i in range(12)]
    items.append({'id': 'PLother', 'title': 'Other game', 'video_count': 1})
    service.playlists.return_value = (items, None)
    tool = PlaylistsTool(service, state)
    assert tool.call({'query': 'mortuary'}).data['total_matches'] == 12
    result = tool.call({'next_page': True})
    assert result.data['total_matches'] == 12
    assert [item['id'] for item in result.data['playlists']] == ['PL010', 'PL011']
    assert service.playlists.call_count == 1


@pytest.mark.parametrize('tool_type', [LatestTool, PlaylistsTool])
def test_explicit_channel_read_only_does_not_launch(tool_type):
    state = YouTubeState()
    service = Mock()
    service.resolve.return_value = {'channel_id': CID, 'title': 'Channel', 'uploads': PID}
    service.latest.return_value = {'video_id': VID, 'title': 'Video'}
    service.playlists.return_value = ([], None)
    with patch('app.youtube.launcher.launch') as launch_mock:
        assert tool_type(service, state).call({'channel': '@example'}).success
        launch_mock.assert_not_called()
    service.resolve.assert_called_once_with('@example')


def test_youtube_response_templates_cover_results_and_errors():
    from app.orchestrator import Orchestrator
    from app.tools import ToolExecutionResult
    render = Orchestrator._render_youtube_conversation
    candidates = render(ToolExecutionResult(True, {'candidates': [{'title': 'Channel', 'handle': '@channel', 'subscribers': 42}]}, tool_name='youtube_open_channel'))
    assert 'Channel' in candidates and '@channel' in candidates and '42' in candidates
    assert 'Opened' in render(ToolExecutionResult(True, {'message': 'Opened in YouTube app window.'}, tool_name='youtube_open_channel'))
    latest = render(ToolExecutionResult(True, {'title': 'Video', 'published_at': '2026-01-01', 'duration': 'PT30S', 'views': 123, 'likes': 5, 'looks_like_short': True, 'video_id': VID, 'description_excerpt': 'x' * 250}, tool_name='youtube_channel_latest_video'))
    assert all(text in latest for text in ('Video', '2026-01-01', 'PT30S', '123', 'Likes: 5', 'Short: yes', VID))
    assert 'x' * 201 not in latest
    listing = render(ToolExecutionResult(True, {'total_matches': 1, 'playlists': [{'number': 1, 'title': 'My list', 'video_count': 3}], 'message': 'Listed.'}, tool_name='youtube_list_playlists'))
    assert 'My list' in listing and '3 videos' in listing
    playing = render(ToolExecutionResult(True, {'message': 'Opened in YouTube app window; playback should start automatically.'}, tool_name='youtube_play'))
    assert 'Opened in YouTube app window' in playing and 'playback' not in playing
    assert 'failed' in render(ToolExecutionResult(False, error='failed', tool_name='youtube_play'))
