import asyncio
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import pytest
from app.media_session import Snapshot, estimate_position, evaluate_playback
from app.youtube.media_tools import MediaController, SeekInput, select_session
from app.youtube.state import YouTubeState

APP = "Chrome._crx_agimnkijcamfeangaknmldooml"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)

def snap(**kw):
    return replace(Snapshot(APP, 4, "Title", "Channel", 10, 100, NOW.isoformat(), NOW, 1.0, True, False, True), **kw)

@pytest.mark.parametrize("s,now,expected,source", [
    (snap(), NOW + timedelta(seconds=5), 15, "extrapolated"),
    (snap(playback_status=5), NOW + timedelta(seconds=5), 10, "raw"),
    (snap(playback_rate=2), NOW + timedelta(seconds=5), 20, "extrapolated"),
    (snap(position_s=99), NOW + timedelta(seconds=5), 100, "extrapolated"),
    (snap(last_updated_time=NOW.replace(tzinfo=None)), NOW + timedelta(seconds=5), 10, "raw"),
    (snap(), NOW.replace(tzinfo=None), 10, "raw"),
])
def test_position(s, now, expected, source):
    result = estimate_position(s, now)
    assert result["position_s"] == expected and result["position_source"] == source

def test_unknown_duration():
    result = estimate_position(snap(duration_s=0), NOW)
    assert result["remaining_s"] is None and result["remaining_reason"]

def test_target_isolation_and_ambiguity():
    state = YouTubeState(playback_destination="brave", playback_title="Title")
    spotify = snap(app_id="Spotify")
    brave = snap(app_id="Brave")
    assert select_session([(1, spotify)], state, APP)[0] is None
    assert select_session([(1, snap()), (2, brave)], state, APP)[0] is None
    assert select_session([(1, snap()), (2, brave)], state, APP, "app")[0][0] == 1
    assert select_session([(1, snap()), (2, brave)], state, APP, "brave")[0][0] == 2
    assert select_session([(1, snap(playback_status=5)), (2, brave)], state, APP)[0][0] == 2
    state.playback_title = "different"
    assert select_session([(2, brave)], state, APP)[0][0] == 2

def controller(first, second=None):
    session = SimpleNamespace(try_pause_async=AsyncMock(return_value=True), try_play_async=AsyncMock(return_value=True),
                              try_change_playback_position_async=AsyncMock(return_value=True))
    manager = SimpleNamespace(get_sessions=Mock(return_value=[session]))
    values = [first, second or first]
    async def factory(): return manager
    async def snapshot(_): return values.pop(0)
    c = MediaController(YouTubeState(), Mock(), factory, snapshot, delay=0)
    return c, session, manager

@pytest.mark.parametrize("action,field", [("pause", "pause_enabled"), ("resume", "play_enabled"), ("seek", "seek_enabled")])
def test_disabled_control(action, field):
    c, session, _ = controller(snap(playback_status=5 if action == "resume" else 4, **{field: False}))
    result = c.run(action, SeekInput(absolute_seconds=3) if action == "seek" else None)
    assert result["status"] == "unavailable"
    session.try_pause_async.assert_not_awaited()
    session.try_play_async.assert_not_awaited()
    session.try_change_playback_position_async.assert_not_awaited()

def test_seek_clamp_and_accepted_unconfirmed():
    c, session, _ = controller(snap(last_updated_time=None), snap(last_updated_time=None))
    result = c.run("seek", SeekInput(absolute_seconds=500))
    assert result["target_s"] == 100 and result["status"] == "requested, not confirmed"
    session.try_change_playback_position_async.assert_awaited_once_with(1_000_000_000)

def test_accepted_pause_confirmed_and_disappearance():
    c, _, _ = controller(snap(), snap(playback_status=5))
    assert c.run("pause")["effect_observed"] is True
    c, session, manager = controller(snap())
    manager.get_sessions.side_effect = [[session], []]
    assert c.run("pause")["status"] == "requested, not confirmed"

def test_spotify_is_never_controlled():
    c, session, _ = controller(snap(app_id="Spotify"))
    assert c.run("pause")["status"] == "session_not_found"
    session.try_pause_async.assert_not_awaited()

def test_nonwindows_unavailable(monkeypatch):
    import app.media_session as media
    monkeypatch.setattr(media.sys, "platform", "linux")
    async def capture(): return await media._manager()
    c = MediaController(YouTubeState(), Mock(), capture)
    assert c.run("status")["status"] == "unavailable"

def test_metadata_cache_exact_match():
    api = Mock()
    api.search.return_value = {"videos": [{"title": "Title", "channel_name": "Channel", "video_id": "abcdefghijk"}]}
    api.metadata.return_value = {"abcdefghijk": {"title": "Title"}}
    c = MediaController(YouTubeState(), api)
    assert c.metadata(snap())["provenance"] == "matched by title and channel, unconfirmed"
    c.metadata(snap())
    assert api.search.call_count == 1

def multi_controller(snapshots, after=None, api=None):
    sessions = [SimpleNamespace(try_pause_async=AsyncMock(return_value=True), try_play_async=AsyncMock(return_value=True),
                                try_change_playback_position_async=AsyncMock(return_value=True)) for _ in snapshots]
    manager = SimpleNamespace(get_sessions=Mock(return_value=sessions))
    reads = {id(session): 0 for session in sessions}
    async def factory(): return manager
    async def snapshot(session):
        index = next(i for i, item in enumerate(sessions) if item is session)
        reads[id(session)] += 1
        if after and reads[id(session)] > 1:
            return after[index]
        return snapshots[index]
    c = MediaController(YouTubeState(), api or Mock(), factory, snapshot, delay=0)
    return c, sessions


def test_verified_reference_targets_only_bound_session():
    from app.youtube.media_tools import Empty
    app = snap(title='Title', session_id='one')
    other = snap(app_id='Brave', title='Other')
    c, sessions = multi_controller([app, other], [replace(app, playback_status=5), other])
    c.state.references.bind('youtube_video', 'abcdefghijk', 'Title', {'app_id': APP, 'smtc_session_id': 'one', 'channel_name': 'Channel', 'channel_id': 'UC1', 'channel_verified': True, 'write_ok': True}, verified=True)
    result = c.run('pause', Empty(reference=True))
    assert result['status'] == 'confirmed'
    sessions[0].try_pause_async.assert_awaited_once()
    sessions[1].try_pause_async.assert_not_awaited()


def test_unverified_or_changed_reference_does_not_pause():
    from app.youtube.media_tools import Empty
    c, sessions = multi_controller([snap(title='Another video', session_id='one')])
    assert 'Which video' in c.run('pause', Empty(reference=True))['message']
    c.state.references.bind('youtube_video', 'abcdefghijk', 'Original', {'app_id': APP, 'smtc_session_id': 'one', 'channel_name': 'Channel', 'channel_id': 'UC1', 'channel_verified': True, 'write_ok': True}, verified=True)
    result = c.run('pause', Empty(reference=True))
    assert 'Another video' in result['message'] and 'Original' in result['message']
    sessions[0].try_pause_async.assert_not_awaited()


def test_missing_artist_reference_allows_media_control_without_write_permission():
    from app.youtube.media_tools import Empty
    current = snap(title='Title', artist='', session_id='one')
    c, sessions = multi_controller([current], [replace(current, playback_status=5)])
    ref = c.state.references.bind('youtube_video', 'abcdefghijk', 'Title',
                                  {'app_id': APP, 'smtc_session_id': 'one', 'channel_name': 'Channel', 'channel_id': 'UC1', 'write_ok': False}, verified=True)
    assert c.run('pause', Empty(reference=True))['status'] == 'confirmed'
    assert ref.data['write_ok'] is False
    sessions[0].try_pause_async.assert_awaited_once()


def test_same_title_wrong_channel_is_not_controlled():
    from app.youtube.media_tools import Empty
    c, sessions = multi_controller([snap(title='Title', artist='Other', session_id='one')])
    c.state.references.bind('youtube_video', 'abcdefghijk', 'Title',
                            {'app_id': APP, 'smtc_session_id': 'one', 'channel_name': 'Channel', 'channel_id': 'UC1', 'channel_verified': True, 'write_ok': True}, verified=True)
    assert c.run('pause', Empty(reference=True))['status'] == 'needs_choice'
    sessions[0].try_pause_async.assert_not_awaited()


def test_missing_artist_does_not_prevent_session_level_control():
    from app.youtube.media_tools import Empty
    c, sessions = multi_controller([snap(title='Title', artist='', session_id='one')])
    c.state.references.bind('youtube_video', 'abcdefghijk', 'Title',
                            {'app_id': APP, 'smtc_session_id': 'one', 'channel_name': 'Channel', 'channel_id': 'UC1', 'channel_verified': True, 'write_ok': True}, verified=True)
    assert c.run('pause', Empty(reference=True))['status'] == 'requested, not confirmed'
    sessions[0].try_pause_async.assert_awaited_once()


def test_same_app_multiple_sessions_are_not_guessed():
    from app.youtube.media_tools import Empty
    c, sessions = multi_controller([snap(title='Title', session_id='one'), snap(title='Title', session_id='two')])
    c.state.references.bind('youtube_video', 'abcdefghijk', 'Title', {'app_id': APP, 'smtc_session_id': 'one', 'channel_name': 'Channel', 'channel_id': 'UC1', 'channel_verified': True, 'write_ok': True}, verified=True)
    assert 'Which session' in c.run('pause', Empty(reference=True))['message']
    for session in sessions:
        session.try_pause_async.assert_not_awaited()


def test_changed_video_question_is_pending_and_yes_does_not_bypass_verification():
    from app.fake_provider import FakeLLMProvider
    from app.orchestrator import Orchestrator
    from app.session import ConversationState
    from app.tools import ToolRegistry
    from app.youtube.media_tools import PauseTool
    c, sessions = multi_controller([snap(title='Another video', session_id='one')])
    c.state.references.bind('youtube_video', 'abcdefghijk', 'Original', {'app_id': APP, 'smtc_session_id': 'one', 'channel_name': 'Channel', 'channel_id': 'UC1', 'channel_verified': True, 'write_ok': True}, verified=True)
    state = ConversationState(youtube=c.state)
    agent = Orchestrator(FakeLLMProvider([]), ToolRegistry([PauseTool(c)]), state=state)
    assert 'Do you mean this one?' in agent.process('pause it')
    assert state.pending_clarification and state.pending_clarification.owning_tool == 'youtube_pause'
    assert 'verify' in agent.process('yes')
    assert state.pending_clarification is None
    sessions[0].try_pause_async.assert_not_awaited()

def test_both_playing_needs_choice_no_action():
    c, sessions = multi_controller([snap(title="App title"), snap(app_id="Brave", title="Brave title")])
    result = c.run("pause")
    assert result["status"] == "needs_choice" and "Which" in result["message"]
    assert result["candidates"] == [{"app": "app", "title": "App title", "state": "PLAYING"},
                                    {"app": "Brave", "title": "Brave title", "state": "PLAYING"}]
    for session in sessions: session.try_pause_async.assert_not_awaited()

def test_explicit_brave_and_one_eligible():
    from app.youtube.media_tools import Empty
    app = snap(title="App title")
    brave = snap(app_id="Brave", title="Brave title")
    c, sessions = multi_controller([app, brave], [app, replace(brave, playback_status=5)])
    result = c.run("pause", Empty(target="brave"))
    assert result["status"] == "confirmed" and "Brave title" in result["message"] and "Brave" in result["message"]
    sessions[0].try_pause_async.assert_not_awaited()
    sessions[1].try_pause_async.assert_awaited_once()
    paused = replace(app, playback_status=5)
    c, sessions = multi_controller([paused, brave], [paused, replace(brave, playback_status=5)])
    result = c.run("pause")
    assert result["status"] == "confirmed" and result["target"] == "brave"
    sessions[0].try_pause_async.assert_not_awaited()
    sessions[1].try_pause_async.assert_awaited_once()

def test_single_candidate_and_wrong_state_message():
    current = snap(app_id="Brave", title="A video")
    c, sessions = multi_controller([current], [replace(current, playback_status=5)])
    result = c.run("pause")
    assert result["message"] == "Paused 'A video' in Brave."
    sessions[0].try_pause_async.assert_awaited_once()
    c, sessions = multi_controller([replace(current, playback_status=5)])
    result = c.run("pause")
    assert result["status"] == "no_matching_state" and "paused" in result["message"] and "Brave" in result["message"]
    sessions[0].try_pause_async.assert_not_awaited()

def test_status_never_uses_api_and_details_caches():
    from app.youtube.media_tools import DetailsInput
    api = Mock()
    api.search.return_value = {"videos": [{"title": "Title", "channel_name": "Channel", "video_id": "abcdefghijk"}]}
    api.metadata.return_value = {"abcdefghijk": {"view_count": 123, "like_count": 5}}
    c, _ = multi_controller([snap()], api=api)
    assert c.run("status")["status"] == "ok"
    api.search.assert_not_called()
    api.metadata.assert_not_called()
    result = c.run("details", DetailsInput(fields=["views"]))
    assert result["details"] == {"views": 123} and result["provenance"] == "matched by title and channel, unconfirmed"
    assert c.run("details", DetailsInput(fields=["likes"]))["details"] == {"likes": 5}
    assert api.search.call_count == api.metadata.call_count == 1

def test_details_failure_stops_with_clear_message():
    from app.youtube.media_tools import DetailsInput
    api = Mock()
    api.search.return_value = {"videos": []}
    c, _ = multi_controller([snap()], api=api)
    result = c.run("details", DetailsInput(fields=["views"]))
    assert result["status"] == "not_found" and "No matching video details" in result["message"]
    api.metadata.assert_not_called()

def test_choice_target_in_audit_log(caplog):
    import logging
    from app.youtube.media_tools import PauseTool
    c, _ = multi_controller([snap()], [snap(playback_status=5)])
    with caplog.at_level(logging.INFO, logger="jarvis.audit"):
        result = PauseTool(c).call({"target": "app"})
    assert result.data["target"] == "app" and '"chosen_target": "app"' in caplog.text

def test_details_uses_one_search_page_and_logs_quota(caplog):
    import logging
    import httpx
    from app.youtube_api import YouTubeAPI
    from app.youtube.media_tools import DetailsInput
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json={"items": [{"id": {"videoId": "abcdefghijk"}, "snippet": {"title": "Title", "channelTitle": "Channel"}}], "nextPageToken": "more"})
        return httpx.Response(200, json={"items": [{"id": "abcdefghijk", "snippet": {"title": "Title", "channelTitle": "Channel"}, "statistics": {"viewCount": "123"}}]})
    api = YouTubeAPI("test-key", transport=httpx.MockTransport(handler))
    c, _ = multi_controller([snap()], api=api)
    with caplog.at_level(logging.INFO, logger="jarvis.youtube"):
        result = c.run("details", DetailsInput(fields=["views"]))
    assert result["details"] == {"views": 123}
    assert calls == ["/youtube/v3/search", "/youtube/v3/videos"]
    assert "search estimated quota units: 100" in caplog.text
    assert "videos estimated quota units: 1" in caplog.text

def test_details_api_failure_is_unavailable():
    from app.youtube.media_tools import DetailsInput
    api = Mock()
    api.search.side_effect = RuntimeError("network error")
    c, _ = multi_controller([snap()], api=api)
    result = c.run("details", DetailsInput(fields=["views"]))
    assert result["status"] == "unavailable" and "API" in result["message"]
    api.metadata.assert_not_called()

def test_ambiguity_cannot_be_bypassed_in_same_turn():
    from app.youtube.media_tools import Empty
    c, sessions = multi_controller([snap(), snap(app_id="Brave")])
    assert c.run("pause")["status"] == "needs_choice"
    assert c.run("pause", Empty(target="app"))["status"] == "needs_choice"
    for session in sessions: session.try_pause_async.assert_not_awaited()
    c.state.turn += 1
    assert c.run("pause", Empty(target="app"))["request_accepted"] is True

def test_launched_video_id_works_without_artist():
    from app.youtube.media_tools import DetailsInput
    api = Mock()
    api.metadata.return_value = {"abcdefghijk": {"view_count": 7}}
    c, _ = multi_controller([snap(app_id="Brave", artist="")], api=api)
    c.state.playback_destination = "brave"
    c.state.playback_title = "Title"
    c.state.playback_video_id = "abcdefghijk"
    result = c.run("details", DetailsInput(fields=["views"]))
    assert result["details"] == {"views": 7}
    api.search.assert_not_called()
    api.metadata.assert_called_once_with(["abcdefghijk"])

def test_hindi_unicode_title_normalization_with_channel():
    from app.youtube.media_tools import DetailsInput
    api = Mock()
    api.search.return_value = {"videos": [{"title": "छाता बंद करने की कोशिश में Bapuji ने करदी गड़बड़ | Taarak Mehta Ka Ooltah Chashmah", "channel_name": "Sony SAB", "video_id": "8RXIBWx-nQI"}]}
    api.metadata.return_value = {"8RXIBWx-nQI": {"like_count": 42}}
    c, _ = multi_controller([snap(title="छाता बंद करने की कोशिश में Bapuji ने करदी गड़बड़ | Taarak Mehta Ka Ooltah Chashmah", artist="Sony SAB")], api=api)
    result = c.run("details", DetailsInput(fields=["likes"]))
    assert result["details"] == {"likes": 42}
    assert result["provenance"] == "matched by title and channel, unconfirmed"
