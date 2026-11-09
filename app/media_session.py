"""Read-only Windows media-session evidence; no media transport controls."""
from __future__ import annotations

import asyncio
import math
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timezone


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
    value = unicodedata.normalize("NFC", (title or "").strip()).casefold()
    if value.endswith(" - youtube"):
        value = value[:-10].strip()
    return value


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
    capture = capture or (lambda: asyncio.run(_capture()))
    first = []
    try:
        first = capture()
        sleep(delay)
        second = capture()
        return evaluate_playback(app_id, expected_title, first, second, expect_advancement=expect_advancement)
    except Exception:
        return Verification("unavailable", "Media session unavailable", snapshots=tuple(s for s in first if s.app_id == app_id))
