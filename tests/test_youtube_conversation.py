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
        PlayTool(service, state).call({'target': 'playlist', 'ref': '2'})
        service.first_video.assert_called_once_with('PLsecond')
        PlayTool(service, state).call({'target': 'video', 'ref': 'latest'})
        assert opening.call_count == 2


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
    calls = [('youtube_open_channel', {'handle_or_name': '@channel'}), ('youtube_channel_latest_video', {}), ('youtube_list_playlists', {}), ('youtube_play', {'target': 'playlist', 'ref': 'that playlist'})]
    provider = FakeLLMProvider([response for name, args in calls for response in (LLMResponse(tool_call=ToolCall(name, args)), LLMResponse(text='Done'))])
    registry = ToolRegistry([OpenChannelTool(service, state.youtube), LatestTool(service, state.youtube), PlaylistsTool(service, state.youtube), PlayTool(service, state.youtube)])
    agent = Orchestrator(provider, registry, state=state)
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        for prompt in ['open xyz channel', 'tell me about their latest video', 'what playlists does it have', 'play that playlist']:
            assert agent.process(prompt) == 'Done'
    assert service.first_video.call_args.args == (PID,)
    assert {call.tool_call.name for call in provider.calls if call.tool_call} == {x[0] for x in calls}


def test_plain_name_search_cost_and_ambiguity(caplog):
    import httpx
    from app.youtube_api import YouTubeAPI
    def handler(request):
        assert request.url.path.endswith('/search')
        assert request.url.params['type'] == 'channel'
        return httpx.Response(200, json={'items': [
            {'snippet': {'channelId': CID, 'title': 'One'}},
            {'snippet': {'channelId': 'UC' + 'b' * 22, 'title': 'Two'}}]})
    service = YouTubeService(YouTubeAPI('test-key', transport=httpx.MockTransport(handler)))
    with caplog.at_level('INFO', logger='jarvis.youtube'):
        result = service.resolve('Some channel')
    assert len(result['candidates']) == 2
    assert 'estimated quota units: 100' in caplog.text
    assert 'test-key' not in caplog.text


def test_second_one_ordinal_and_untrusted_url():
    state, service = setup()
    state.last_playlists = [(PID, 'first'), ('PLsecond', 'second')]
    service.first_video.return_value = VID
    with patch('app.youtube.tools._open', return_value=Mock(success=True)):
        assert PlayTool(service, state).call({'target': 'playlist', 'ref': 'second one'}).success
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
    assert first.data['has_more'] and 'more available' in first.data['message']
    second = tool.call({'next_page': True})
    assert second.data['playlists'][0]['id'] == 'PL010'
    assert state.last_playlists[0][0] == 'PL010'
    assert len(second.data['playlists']) == 10
