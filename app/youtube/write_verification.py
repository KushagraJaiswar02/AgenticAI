"""Live, uncached video-target checks for future authenticated write tools."""
from __future__ import annotations

import math
import re

from app.audit import AuditLogger
from app.media_session import capture_sessions, configured_app_id, normalize_channel, normalize_title, eligible_youtube_app_ids
from app.youtube_identity import VIDEO_ID


def duration_seconds(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?', value)
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (float(part or 0) for part in match.groups())
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total if math.isfinite(total) and total > 0 else None


def verify_write_target(binding, api, *, capture=None, app_id=None, audit_logger=None):
    """Check fresh API metadata and every eligible session; never caches authorization."""
    audit = audit_logger or AuditLogger()
    reasons, passed = [], []
    title = channel = duration = None
    try:
        if binding is None or binding.kind != 'youtube_video' or not VIDEO_ID.fullmatch(binding.id):
            raise ValueError('No valid bound YouTube video')
        metadata = api.metadata([binding.id]).get(binding.id)
        if not isinstance(metadata, dict) or metadata.get('video_id') != binding.id:
            raise ValueError('API metadata for the bound video is unavailable')
        title, channel, duration = metadata.get('title'), metadata.get('channel_name'), metadata.get('duration')
        expected_id = binding.data.get('channel_id')
        if not expected_id or metadata.get('channel_id') != expected_id:
            reasons.append('API channel ID is missing or changed')
        if not normalize_title(title) or normalize_title(title) != normalize_title(binding.title):
            reasons.append('API title is missing or changed')
        if not normalize_channel(channel) or normalize_channel(channel) != normalize_channel(binding.data.get('channel_name')):
            reasons.append('API channel name is missing or changed')
        expected_duration = duration_seconds(duration)
        if expected_duration is None:
            reasons.append('API duration is missing or invalid')
        elif duration_seconds(binding.data.get('duration')) != expected_duration:
            reasons.append('API duration changed since binding')
        app_id = app_id or configured_app_id()
        all_sessions = (capture or capture_sessions)()
        eligible = eligible_youtube_app_ids(app_id)
        if any(s.app_id not in eligible and s.app_id.casefold().startswith(('chrome', 'brave')) for s in all_sessions):
            reasons.append('An unrecognized browser media session may be playing YouTube')
        sessions = [s for s in all_sessions if s.app_id in eligible]
        if not sessions:
            reasons.append('No eligible YouTube media sessions are available')
        else:
            if normalize_title(title) and all(normalize_title(s.title) == normalize_title(title) for s in sessions):
                passed.append('title')
            else:
                reasons.append('Session titles are missing, disagree, or do not match the video')
            if normalize_channel(channel) and all(normalize_channel(s.artist) == normalize_channel(channel) for s in sessions):
                passed.append('channel')
            else:
                reasons.append('Session channels are missing, disagree, or do not match the video')
            if expected_duration is not None and all(
                isinstance(s.duration_s, (int, float)) and not isinstance(s.duration_s, bool)
                and math.isfinite(s.duration_s) and s.duration_s > 0 and abs(s.duration_s - expected_duration) <= 2
                for s in sessions
            ):
                passed.append('duration')
            else:
                reasons.append('Session duration is missing or differs by more than two seconds')
    except ValueError as exc:
        safe_errors = {'No valid bound YouTube video', 'API metadata for the bound video is unavailable'}
        reasons.append(str(exc) if str(exc) in safe_errors else 'Unable to verify the bound video using live sessions and API metadata')
    except Exception:
        reasons.append('Unable to verify the bound video using live sessions and API metadata')
    ok = not reasons and set(passed) == {'title', 'channel', 'duration'}
    message = f'Verified: {title} ({channel}, {duration})' if ok else 'Write verification failed: ' + '; '.join(reasons)
    audit.record(tool_name='youtube_write_verification', execution_result='verified' if ok else 'not_verified',
                 checks_passed=passed, failure_reasons=reasons)
    return {'ok': ok, 'write_ok': ok, 'reasons': reasons, 'checks_passed': passed, 'message': message}
