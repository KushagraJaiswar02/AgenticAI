from unittest.mock import Mock, patch
from app.media_session import LaunchVerification
from app.tools import ToolExecutionResult
from app.youtube.state import YouTubeState
from app.youtube.tools import PlayTool


def test_recents_focus_search_cache_and_ambiguity():
    state = YouTubeState()
    service = Mock()
    ids = ['abcdefghijk', 'lmnopqrstuv', 'ABCDEFGHIJK']
    titles = ['Zalima Song', 'Other Song', 'Zalima Live']
    def search(query, limit):
        index = {'zalima': 0, 'other': 1, 'live version': 2}[query]
        return {'videos': [{'video_id': ids[index], 'title': titles[index], 'channel_name': 'Artist'}]}
    service.api.search.side_effect = search
    service.api.metadata.side_effect = lambda values: {values[0]: {'video_id': values[0], 'title': titles[ids.index(values[0])], 'channel_name': 'Artist'}}
    play = PlayTool(service, state)
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {})), \
         patch('app.media_session.verify_launch', return_value=LaunchVerification('unavailable', 'not playing')):
        assert play.call({'kind': 'video', 'ref': 'zalima'}).success
        assert play.call({'kind': 'video', 'ref': 'other'}).success
        assert state.references.focus['youtube_video'].id == ids[1]
        assert not state.references.slots.get('youtube_video')
        assert play.call({'kind': 'video', 'ref': 'ZALIMA'}).success
        assert service.api.search.call_count == 2
        assert play.call({'kind': 'video', 'ref': 'live version'}).success
        result = play.call({'kind': 'video', 'ref': 'zalima'})
        assert result.data['status'] == 'needs_choice'
        assert [x['id'] for x in result.data['candidates']] == [ids[2], ids[0]]
        state.references.recent_videos.clear()
        assert play.call({'kind': 'video', 'ref': 'other'}).success
        assert service.api.search.call_count == 3



def test_perception_pending_name_resumes_original_action_and_searches_once():
    from app.fake_provider import FakeLLMProvider
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import Tool, ToolRegistry
    from app.youtube.perception import PerceptionInput
    class Perception(Tool):
        name = 'youtube_perception'
        input_model = PerceptionInput
        def __init__(self, state):
            self.state = state
            self.api = Mock()
            self.api.search.return_value = {'videos': [{'video_id': 'abcdefghijk', 'title': 'Zalima Song', 'channel_name': 'Artist'}]}
            self.calls = []
        def execute(self, arguments):
            self.calls.append(arguments.video)
            ref = self.state.references.focus.get('youtube_video')
            if not arguments.video and not ref:
                return ToolExecutionResult(False, error='Which video do you mean?')
            return ToolExecutionResult(True, {'message': 'Perception of ' + (arguments.video or ref.id)})
    state = ConversationState()
    tool = Perception(state.youtube)
    provider = FakeLLMProvider([])
    agent = Orchestrator(provider, ToolRegistry([tool]), state=state)
    assert 'Which video' in agent.process('what is its public perception?')
    assert state.pending_clarification.missing_slot == '__youtube_target'
    assert agent.process('zalima song') == 'Perception of abcdefghijk'
    assert tool.calls == [None, 'abcdefghijk']
    assert tool.api.search.call_count == 1 and not provider.calls
    assert state.pending_clarification is None


def test_unrelated_pending_reply_falls_through():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse
    from app.orchestrator import Orchestrator
    from app.session import ConversationState, PendingClarification
    state = ConversationState()
    state.pending_clarification = PendingClarification('public perception?', 'youtube_perception', 'youtube_perception', {},
                                                      '__youtube_target', [], 'req', state.conversation_id)
    agent = Orchestrator(FakeLLMProvider([LLMResponse(text='fresh request')]), state=state)
    assert agent.process('what is the weather?') == 'fresh request'
    assert state.pending_clarification is None


def test_perception_resolves_previous_focus_and_ambiguous_names():
    from app.fake_provider import FakeLLMProvider
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import Tool, ToolRegistry
    from app.youtube.perception import PerceptionInput
    class Perception(Tool):
        name = 'youtube_perception'
        input_model = PerceptionInput
        def __init__(self, state): self.state = state
        def execute(self, arguments):
            identifier = arguments.video or self.state.references.focus['youtube_video'].id
            return ToolExecutionResult(True, {'message': identifier})
    state = ConversationState()
    refs = state.youtube.references
    refs.set_focus('youtube_video', 'abcdefghijk', 'Zalima Original', {'channel_name': 'Artist'})
    refs.set_focus('youtube_video', 'lmnopqrstuv', 'Zalima Live', {'channel_name': 'Artist'})
    agent = Orchestrator(FakeLLMProvider([]), ToolRegistry([Perception(state.youtube)]), state=state)
    assert agent.process('what is its public perception?') == 'lmnopqrstuv'
    assert agent.process('what about the first one?') == 'abcdefghijk'
    result = agent.process('public perception of zalima')
    assert '1.' in result and '2.' in result
    assert agent.process('2') == 'lmnopqrstuv'


def test_verifier_logs_all_sessions_and_rejection_reasons(caplog):
    import logging
    from app.media_session import verify_launch
    from tests.test_youtube_launch_binding import snap
    sessions = [snap(title='Song', app='app'), snap(title='Advertisement', app='OtherApp', status=5)]
    with caplog.at_level(logging.INFO, logger='jarvis.youtube'):
        result = verify_launch('app', 'Song', 'Artist', None, capture=lambda: sessions, timeout=0)
    assert result.outcome == 'verified'
    assert 'Advertisement' in caplog.text and 'OtherApp' in caplog.text
    assert 'app_identity_mismatch' in caplog.text and 'title_mismatch' in caplog.text and 'not_playing' in caplog.text


def test_unverified_focus_supports_stats_but_never_writes_or_pauses_other_session():
    from app.youtube.media_tools import DetailsTool, Empty
    from app.youtube.rating_tools import LikeTool
    from tests.test_youtube_media_controls import controller, snap
    c, session, _ = controller(snap(title='Different video'))
    c.state.references.set_focus('youtube_video', 'abcdefghijk', 'Zalima', {'channel_name': 'Artist'})
    c.api.metadata.return_value = {'abcdefghijk': {'title': 'Zalima', 'video_id': 'abcdefghijk', 'view_count': 42}}
    stats = DetailsTool(c).call({'reference': True, 'fields': ['views']})
    assert stats.success and stats.data['details']['views'] == 42
    assert "couldn't confirm" in c.run('pause', Empty(reference=True))['message']
    session.try_pause_async.assert_not_awaited()
    auth = Mock()
    rating = LikeTool(c.state, c.api, auth=auth)
    assert 'Which video' in rating.call({}).error
    auth.assert_not_called()


def test_named_video_stats_use_recents_and_update_focus_without_search():
    from app.fake_provider import FakeLLMProvider
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import ToolRegistry
    from app.youtube.media_tools import MediaController, DetailsTool
    state = ConversationState()
    refs = state.youtube.references
    refs.set_focus('youtube_video', 'abcdefghijk', 'Zalima Song', {'channel_name': 'Artist'})
    refs.set_focus('youtube_video', 'lmnopqrstuv', 'Other Video', {'channel_name': 'Artist'})
    api = Mock()
    api.metadata.return_value = {'abcdefghijk': {'video_id': 'abcdefghijk', 'title': 'Zalima Song', 'view_count': 42}}
    agent = Orchestrator(FakeLLMProvider([]), ToolRegistry([DetailsTool(MediaController(state.youtube, api))]), state=state)
    answer = agent.process('how many views does zalima have?')
    assert 'Views: 42' in answer
    assert refs.focus['youtube_video'].id == 'abcdefghijk'
    api.search.assert_not_called()


def test_ambiguous_play_choice_preserves_original_action_and_id_case():
    from app.fake_provider import FakeLLMProvider
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import ToolRegistry
    state = ConversationState()
    refs = state.youtube.references
    refs.set_focus('youtube_video', 'abcdefghijk', 'Zalima Original', {'channel_name': 'Artist'})
    refs.set_focus('youtube_video', 'ABCDEFGHIJK', 'Zalima Live', {'channel_name': 'Artist'})
    service = Mock()
    service.api.metadata.return_value = {'abcdefghijk': {'video_id': 'abcdefghijk', 'title': 'Zalima Original'}}
    agent = Orchestrator(FakeLLMProvider([]), ToolRegistry([PlayTool(service, state.youtube)]), state=state)
    with patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {})) as launch, \
         patch('app.media_session.verify_launch', return_value=LaunchVerification('unavailable', 'test')):
        answer = agent.process('play zalima')
        assert '1.' in answer and '2.' in answer and not launch.called
        agent.process('1')
        assert 'v=ABCDEFGHIJK' in launch.call_args.args[0]
        service.api.search.assert_not_called()
