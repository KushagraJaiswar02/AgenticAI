import os
from dataclasses import replace
from unittest.mock import Mock

import pytest
from app.media_session import Snapshot, evaluate_playback, verify_playback

APP = "verified-app"

def snap(**kwargs):
    base = Snapshot(APP, 4, "A Video - YouTube", "artist", 1.0, 100.0, "now")
    return replace(base, **kwargs)


def test_advancing_and_cached():
    assert evaluate_playback(APP, " a VIDEO ", [snap()], [snap(position_s=3)]).evidence_level == "position_advancing"
    result = evaluate_playback(APP, "A video", [snap()], [snap()])
    assert (result.outcome, result.evidence_level) == ("verified", "status_only")
    assert len(result.snapshots) == 2


def test_html_encoded_title_matches_decoded_media_session():
    current = snap(title='Arijit Singh & Harshdeep Kaur')
    assert evaluate_playback(APP, 'Arijit Singh &amp; Harshdeep Kaur', [current], [current]).outcome == 'verified'
    assert evaluate_playback(APP, 'Arijit Singh &amp; Harshdeep Kaur', [current], [snap(title='Other')]).outcome == 'title_mismatch'


def test_stalled_when_advancement_known_reliable():
    assert evaluate_playback(APP, "a video", [snap()], [snap()], expect_advancement=True).outcome == "position_stalled"


@pytest.mark.parametrize("second, outcome", [
    ([snap(playback_status=5)], "not_playing"),
    ([snap(title="other")], "title_mismatch"),
    ([], "session_not_found"),
    ([snap(playback_status=None)], "unavailable"),
])
def test_unverified_outcomes(second, outcome):
    assert evaluate_playback(APP, "a video", [snap()], second).outcome == outcome


def test_other_app_cannot_verify():
    other = snap(app_id="Brave")
    assert evaluate_playback(APP, "a video", [other], [other]).outcome == "session_not_found"
    assert evaluate_playback(APP, "a video", [snap(playback_status=5), other], [snap(playback_status=5), other]).outcome == "not_playing"


def test_duplicate_sessions_are_ambiguous():
    assert evaluate_playback(APP, "a video", [snap(), snap()], [snap()]).outcome == "unavailable"


def test_capture_failure_and_missing_dependency():
    def missing():
        raise ImportError("winrt")
    assert verify_playback(APP, "a video", capture=missing).outcome == "unavailable"
    capture = Mock(side_effect=[[snap()], OSError("closed")])
    assert verify_playback(APP, "a video", capture=capture, sleep=lambda _: None).outcome == "unavailable"
    assert verify_playback(None, "a video").outcome == "unavailable"


def test_verification_takes_two_snapshots():
    capture = Mock(side_effect=[[snap()], [snap(position_s=2)]])
    sleep = Mock()
    assert verify_playback(APP, "a video", capture=capture, sleep=sleep).outcome == "verified"
    sleep.assert_called_once_with(2.0)


@pytest.mark.skipif(os.getenv("JARVIS_TEST_LIVE_SMTC") != "1", reason="Live SMTC opt-in")
def test_live_smtc():
    import asyncio
    from app.media_session import _manager, _snapshot, configured_app_id
    async def exercise():
        manager = await _manager()
        matches = [x for x in manager.get_sessions() if x.source_app_user_model_id == configured_app_id()]
        assert len(matches) == 1
        session = matches[0]
        original = await _snapshot(session)
        assert original.playback_status == 4 and original.seek_enabled and original.pause_enabled
        try:
            assert await session.try_pause_async()
            await asyncio.sleep(1)
            paused = await _snapshot(session)
            assert paused.playback_status == 5 and paused.play_enabled
            assert await session.try_play_async()
            await asyncio.sleep(1)
            playing = await _snapshot(session)
            assert playing.playback_status == 4 and playing.seek_enabled
            target = min(original.duration_s, original.position_s + 5)
            assert await session.try_change_playback_position_async(int(target * 10_000_000))
            await asyncio.sleep(1)
            after = await _snapshot(session)
            assert abs(after.position_s - target) <= 3
        finally:
            await session.try_change_playback_position_async(int(original.position_s * 10_000_000))
            if original.playback_status == 4:
                await session.try_play_async()
            else:
                await session.try_pause_async()
    asyncio.run(exercise())


def test_installed_launcher_uses_allowlisted_argv(monkeypatch):
    from app.youtube import launcher
    popen = Mock()
    monkeypatch.setattr(launcher.os.path, "isfile", lambda _: True)
    monkeypatch.setattr(launcher.subprocess, "Popen", popen)
    url = launcher.video_url("jfKfPfyJRdk")
    launcher.launch(url, "app", installed=True)
    popen.assert_called_once_with([launcher.CHROME, *launcher.APP_ARGS, url], shell=False)


def test_latest_flow_reports_unverified(monkeypatch):
    from types import SimpleNamespace
    from app.youtube.tools import PlayTool
    from app.tools import ToolExecutionResult
    from app.media_session import LaunchVerification
    from app.reference_store import ReferenceStore
    from unittest.mock import Mock
    import app.youtube.tools as tools
    import app.media_session as media
    state = SimpleNamespace(last_videos=[("jfKfPfyJRdk", "title")], last_playlists=[], current=lambda: True, touch=lambda: None, references=ReferenceStore())
    opened = Mock(return_value=ToolExecutionResult(True, {"message": "opened"}))
    monkeypatch.setattr(tools, "_open", opened)
    monkeypatch.setattr(media, "capture_sessions", lambda: [])
    monkeypatch.setattr(media, "verify_launch", lambda *a, **kw: LaunchVerification("unavailable", "identity unverified"))
    service = Mock()
    service.api.metadata.return_value = {'jfKfPfyJRdk': {'video_id': 'jfKfPfyJRdk', 'title': 'title', 'channel_name': 'channel', 'channel_id': 'UC1', 'duration': 'PT1M'}}
    result = PlayTool(service, state).call({"kind": "video", "ref": "latest"})
    assert result.success and result.data["message"] == "Launched, but couldn't confirm playback: identity unverified"
    assert opened.call_args.kwargs.get("installed", False) is False
def test_capture_inside_running_loop_awaits_coroutine(monkeypatch):
    import asyncio
    import gc
    import warnings

    from app import media_session

    async def capture():
        return ["captured"]

    async def caller():
        try:
            return media_session.capture_sessions()
        except RuntimeError:
            return None

    monkeypatch.setattr(media_session, "_capture", capture)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        result = asyncio.run(caller())
        gc.collect()
    assert not [item for item in caught if "was never awaited" in str(item.message)]
    assert result == ["captured"]

