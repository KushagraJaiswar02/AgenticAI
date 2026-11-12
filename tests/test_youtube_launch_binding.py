from unittest.mock import Mock, patch

from app.media_session import Snapshot, evaluate_launch, normalize_channel, normalize_title, verify_launch, STANDALONE_YOUTUBE_APP_ID
from app.reference_store import ReferenceStore
from app.tools import ToolExecutionResult, ToolRegistry
from app.youtube.state import YouTubeState
from app.youtube.tools import PlayTool
from app.youtube.write_verification import duration_seconds, verify_write_target

APP, VID = 'app', 'abcdefghijk'
META = {'video_id': VID, 'title': 'Song', 'channel_name': 'Channel', 'channel_id': 'UC1', 'duration': 'PT1M40S'}


def snap(title='Song', artist='Channel', duration=100, status=4, app=APP):
    return Snapshot(app, status, title, artist, 1, duration, 'now')


def binding():
    return ReferenceStore().bind('youtube_video', VID, 'Song', {'app_id': APP, 'channel_id': 'UC1',
            'channel_name': 'Channel', 'duration': 'PT1M40S', 'write_ok': True}, verified=True)


def check(sessions, metadata=META):
    api, audit = Mock(), Mock()
    api.metadata.return_value = {VID: metadata}
    result = verify_write_target(binding(), api, capture=lambda: sessions, app_id=APP, audit_logger=audit)
    assert result['write_ok'] == result['ok']
    assert audit.record.call_count == 1
    return result


def test_single_and_two_identical_sessions_pass():
    for sessions in ([snap()], [snap(), snap()]):
        result = check(sessions)
        assert result['ok'] and set(result['checks_passed']) == {'title', 'channel', 'duration'}
        assert result['message'] == 'Verified: Song (Channel, PT1M40S)'


def test_different_videos_and_channels_refused():
    assert not check([snap(), snap(title='Different')])['ok']
    assert not check([snap(artist='Different')])['ok']
    assert not check([snap(), snap(artist='Different')])['ok']


def test_duration_missing_mismatch_and_tolerance():
    assert check([snap(duration=102)])['ok']
    assert not check([snap(duration=102.01)])['ok']
    assert not check([snap(duration=None)])['ok']
    assert not check([snap(duration=float('nan'))])['ok']
    assert not check([])['ok']


def test_missing_artist_and_switched_video_refused():
    assert not check([snap(artist='')])['write_ok']
    assert not check([snap(title='Changed')])['write_ok']


def test_metadata_is_refetched_and_binding_never_caches_write_permission():
    ref = binding()
    assert ref.data['write_ok'] is False
    api, audit = Mock(), Mock()
    api.metadata.side_effect = [{VID: META}, {VID: {**META, 'channel_id': 'different'}}]
    assert verify_write_target(ref, api, capture=lambda: [snap()], app_id=APP, audit_logger=audit)['ok']
    assert not verify_write_target(ref, api, capture=lambda: [snap()], app_id=APP, audit_logger=audit)['ok']
    assert api.metadata.call_count == 2 and ref.data['write_ok'] is False


def test_api_metadata_change_and_lookup_errors_fail_closed():
    assert not check([snap()], {**META, 'duration': 'PT1M41S'})['ok']
    assert not check([snap()], {**META, 'video_id': 'other_id123'})['ok']
    api, audit = Mock(), Mock()
    api.metadata.side_effect = RuntimeError('unavailable')
    result = verify_write_target(binding(), api, capture=lambda: [snap()], app_id=APP, audit_logger=audit)
    assert not result['ok'] and not result['write_ok'] and result['reasons']


def test_unrelated_app_sessions_are_not_treated_as_youtube():
    assert check([snap(), snap(title='Other', app='MusicPlayer')])['ok']
    assert not check([snap(), snap(title='Other', app='Chrome.unrecognized')])['ok']


def test_standalone_youtube_window_is_included_in_write_check():
    assert not check([snap(), snap(title='Other', app=STANDALONE_YOUTUBE_APP_ID)])['ok']
    assert check([snap(app=STANDALONE_YOUTUBE_APP_ID)])['ok']


def test_normalization_and_duration():
    assert normalize_title('  SONG  &amp;  Dance — YouTube ') == 'song & dance'
    assert normalize_channel(' CHANNEL   - Topic ') == 'channel'
    assert duration_seconds('P1DT1H2M3S') == 90123
    assert duration_seconds('PT0S') is None


def test_launch_binds_playing_title_without_session_id():
    s = snap(artist='')
    assert evaluate_launch(APP, 'Song', 'Channel', None, [s]).outcome == 'verified'
    assert verify_launch(APP, 'Song', 'Channel', None, capture=lambda: [], timeout=0).outcome == 'pending'
    service, state = Mock(), YouTubeState()
    service.api.search.return_value = {'videos': [META]}
    service.api.metadata.return_value = {VID: META}
    with patch('app.media_session.configured_app_id', return_value=APP), \
         patch('app.media_session.verify_launch', return_value=evaluate_launch(APP, 'Song', 'Channel', None, [s])), \
         patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        result = PlayTool(service, state).call({'kind': 'video', 'ref': 'song title'})
    ref = state.references.slots['youtube_video'][0]
    assert result.success and ref.id == VID and ref.data['write_ok'] is False
    assert ref.data['duration'] == 'PT1M40S' and ref.data['channel_id'] == 'UC1'


def test_launch_can_observe_a_different_eligible_youtube_source():
    assert evaluate_launch(APP, 'Song', 'Channel', None, [snap(app=STANDALONE_YOUTUBE_APP_ID)]).outcome == 'verified'


def test_audit_records_verification_checks():
    service, state = Mock(), YouTubeState()
    service.api.search.return_value = {'videos': [META]}
    service.api.metadata.return_value = {VID: META}
    registry = ToolRegistry([PlayTool(service, state)])
    verification = evaluate_launch(APP, 'Song', 'Channel', None, [snap(artist='')])
    with patch('app.media_session.configured_app_id', return_value=APP), \
         patch('app.media_session.verify_launch', return_value=verification), \
         patch('app.youtube.tools._open', return_value=ToolExecutionResult(True, {'message': 'Opened'})):
        registry.execute('youtube_play', {'kind': 'video', 'ref': 'song title'})
    assert registry.audit_logger.records[-1]['playback_checks']['channel'] is False
