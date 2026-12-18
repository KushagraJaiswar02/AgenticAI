"""Read-only Windows media-session evidence; no media transport controls."""
from __future__ import annotations

import asyncio
import html
import json
import logging
import math
import re
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

# Observed SMTC identity for Chrome's canonical youtube.com/watch app window.
# This is an exact allowlist entry, not a prefix or arbitrary Chrome identity.
STANDALONE_YOUTUBE_APP_ID = 'Chrome.www.youtube.com_/watch'


def eligible_youtube_app_ids(installed_app_id):
    return {installed_app_id, STANDALONE_YOUTUBE_APP_ID, 'Brave'}


@dataclass(frozen=True)
class Snapshot:
    app_id: str
    playback_status: int | None
    title: str
    artist: str
    position_s: float | None
    duration_s: float | None
    captured_at: str
    last_updated_time: datetime | None = None
    playback_rate: float | None = None
    pause_enabled: bool = False
    play_enabled: bool = False
    seek_enabled: bool = False
    # SMTC currently exposes a source app ID, not a documented per-session ID.
    # A platform adapter may populate this only with an independently stable ID.
    session_id: str | None = None

    @property
    def status(self):
        return {0: "CLOSED", 1: "OPENED", 2: "CHANGING", 3: "STOPPED", 4: "PLAYING", 5: "PAUSED"}.get(self.playback_status, "UNAVAILABLE")


@dataclass(frozen=True)
class Verification:
    outcome: str
    reason: str
    evidence_level: str | None = None
    snapshots: tuple[Snapshot, ...] = ()

    def to_dict(self):
        return asdict(self)


def normalize_title(title):
    value = " ".join(unicodedata.normalize("NFKC", html.unescape(title or "")).casefold().split())
    return re.sub(r"\s*[-–—|]\s*youtube(?:\s+music)?\s*$", "", value).strip()


def normalize_channel(channel):
    value = normalize_title(channel)
    return re.sub(r"\s*[-–—]\s*topic\s*$", "", value).strip()


@dataclass(frozen=True)
class LaunchVerification:
    outcome: str
    reason: str
    session_id: str | None = None
    write_ok: bool = False
    checks: dict | None = None


def _log_verifier_sessions(stage, sessions, app_ids, expected_title):
    try:
        rows = []
        for item in sessions:
            reasons = []
            if item.app_id not in app_ids:
                reasons.append('app_identity_mismatch')
            if normalize_title(item.title) != normalize_title(expected_title):
                reasons.append('title_mismatch')
            if item.playback_status != 4:
                reasons.append('not_playing')
            rows.append({'app_id': item.app_id, 'title': item.title, 'artist': item.artist,
                         'playback_state': item.status, 'rejections': reasons})
        logging.getLogger('jarvis.youtube').info('playback_verifier stage=%s sessions=%s', stage,
                                                json.dumps(rows, ensure_ascii=True))
    except Exception:
        logging.getLogger('jarvis.youtube').warning('playback_verifier diagnostics unavailable')


def evaluate_launch(app_id, title, channel, before, after):
    """Confirm that an eligible session is playing the selected title; not a write check."""
    del before
    checks = {'title': False, 'channel': False, 'playing': False}
    if not app_id or not normalize_title(title):
        return LaunchVerification('unavailable', 'App identity or video title unavailable', checks=checks)
    eligible = eligible_youtube_app_ids(app_id)
    try:
        eligible.add(configured_app_id())
    except (OSError, ValueError, KeyError, TypeError):
        pass
    current = [s for s in after if s.app_id in eligible]
    expected_title, expected_channel = normalize_title(title), normalize_channel(channel)
    matches = [s for s in current if normalize_title(s.title) == expected_title and s.playback_status == 4]
    if not matches:
        return LaunchVerification('pending', 'No matching session is playing', checks=checks)
    checks.update(title=True, playing=True,
                  channel=bool(expected_channel and any(normalize_channel(s.artist) == expected_channel for s in matches)))
    return LaunchVerification('verified', 'A matching title is playing; video identity is not verified', checks=checks)


def capture_sessions():
    def capture():
        return asyncio.run(_capture())

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return capture()
    # The synchronous verifier can be called by a thread that owns an event loop.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(capture).result()


def verify_launch(app_id, title, channel, before, *, capture=None, timeout=8.0, interval=0.5, clock=time.monotonic, sleep=time.sleep):
    capture = capture or capture_sessions
    deadline = clock() + max(0, timeout)
    while True:
        try:
            sessions = capture()
            eligible = eligible_youtube_app_ids(app_id)
            try:
                eligible.add(configured_app_id())
            except (OSError, ValueError, KeyError, TypeError):
                pass
            _log_verifier_sessions('launch', sessions, eligible, title)
            result = evaluate_launch(app_id, title, channel, before, sessions)
        except Exception:
            return LaunchVerification('unavailable', 'Media session unavailable', checks={})
        if result.outcome != 'pending' or clock() >= deadline:
            return result
        sleep(min(interval, max(0, deadline - clock())))


def evaluate_playback(app_id, expected_title, first, second, *, expect_advancement=False):
    """Evaluate two captures; a source ID must already be independently verified."""
    if not app_id or not expected_title or not normalize_title(expected_title):
        return Verification("unavailable", "Verified app identity or expected title unavailable")
    matches1 = [s for s in first if s.app_id == app_id]
    matches2 = [s for s in second if s.app_id == app_id]
    evidence = tuple(matches1 + matches2)
    if not matches1 or not matches2:
        return Verification("session_not_found", "App media session not found in both snapshots", snapshots=evidence)
    if len(matches1) != 1 or len(matches2) != 1:
        return Verification("unavailable", "Multiple app media sessions cannot be isolated", snapshots=evidence)
    a, b = matches1[0], matches2[0]
    title = normalize_title(expected_title)
    if normalize_title(a.title) != title or normalize_title(b.title) != title:
        return Verification("title_mismatch", "Expected title did not match", snapshots=evidence)
    if a.playback_status is None or b.playback_status is None:
        return Verification("unavailable", "Playback status unavailable", snapshots=evidence)
    if a.playback_status != 4 or b.playback_status != 4:
        return Verification("not_playing", "Playback is paused or stopped", snapshots=evidence)
    valid = all(isinstance(x, (int, float)) and math.isfinite(x) and x >= 0 for x in (a.position_s, b.position_s))
    if (valid and b.position_s > a.position_s) or (a.last_updated_time is not None and b.last_updated_time is not None and b.last_updated_time > a.last_updated_time):
        return Verification("verified", "Playback position advanced", "position_advancing", evidence)
    if expect_advancement and valid and b.position_s == a.position_s:
        return Verification("position_stalled", "Playback position stalled", snapshots=evidence)
    return Verification("verified", "Playing status observed; position is unavailable or cached", "status_only", evidence)


def estimate_position(snapshot, now=None):
    now = now or datetime.now(timezone.utc)
    updated = snapshot.last_updated_time
    position = snapshot.position_s
    if position is None or not math.isfinite(position):
        return {"position_s": None, "remaining_s": None, "position_source": "raw", "remaining_reason": "Position unavailable"}
    source = "raw"
    if (snapshot.playback_status == 4 and updated is not None and updated.tzinfo is not None
            and now.tzinfo is not None and snapshot.playback_rate is not None
            and math.isfinite(snapshot.playback_rate)):
        position += max(0, (now.astimezone(timezone.utc) - updated.astimezone(timezone.utc)).total_seconds()) * snapshot.playback_rate
        source = "extrapolated"
    position = max(0.0, position)
    end = snapshot.duration_s
    known = end is not None and math.isfinite(end) and end > 0
    if known:
        position = min(position, end)
    return {"position_s": position, "remaining_s": max(0.0, end-position) if known else None,
            "position_source": source, "remaining_reason": None if known else "Duration unavailable or livestream"}


def configured_app_id():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[1] / "config.json").read_text(encoding="utf-8"))
    value = data["youtube_app"]["smtc_app_id"]
    if not isinstance(value, str) or not value.startswith("Chrome._crx_"):
        raise ValueError("Invalid YouTube SMTC identity")
    return value


def _seconds(value):
    try:
        return value.total_seconds()
    except (AttributeError, TypeError, OverflowError):
        return None


async def _manager():
    if sys.platform != "win32":
        raise RuntimeError("Windows media sessions are unavailable on this platform")
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager
    return await GlobalSystemMediaTransportControlsSessionManager.request_async()


async def _snapshot(session):
    properties = await session.try_get_media_properties_async()
    playback = session.get_playback_info()
    timeline = session.get_timeline_properties()
    controls = playback.controls
    updated = timeline.last_updated_time
    if updated is not None and updated.tzinfo is not None:
        updated = updated.astimezone(timezone.utc)
    else:
        updated = None
    return Snapshot(session.source_app_user_model_id, int(playback.playback_status),
                    properties.title or "", properties.artist or "", _seconds(timeline.position),
                    _seconds(timeline.end_time), datetime.now(timezone.utc).isoformat(), updated,
                    playback.playback_rate, bool(controls.is_pause_enabled), bool(controls.is_play_enabled),
                    bool(controls.is_playback_position_enabled))


async def _capture():
    manager = await _manager()
    return [await _snapshot(s) for s in manager.get_sessions()]


def verify_playback(app_id, expected_title, *, capture=None, delay=2.0, sleep=time.sleep, expect_advancement=False):
    if not app_id:
        return Verification("unavailable", "Installed app media-session identity has not been verified")
    capture = capture or capture_sessions
    first = []
    try:
        first = capture()
        _log_verifier_sessions('playback_first', first, {app_id}, expected_title)
        sleep(delay)
        second = capture()
        _log_verifier_sessions('playback_second', second, {app_id}, expected_title)
        return evaluate_playback(app_id, expected_title, first, second, expect_advancement=expect_advancement)
    except Exception:
        return Verification("unavailable", "Media session unavailable", snapshots=tuple(s for s in first if s.app_id == app_id))
