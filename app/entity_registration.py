"""Bounded post-execution mapping of trusted tool results to conversation entities."""
from __future__ import annotations

import logging
import re
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from app.browser_security import validate_browser_url
from app.entity_context import EntityProvenance, EntityReference
from app.youtube_identity import VIDEO_ID

active_conversation = ContextVar("entity_registration_conversation", default=None)
_log = logging.getLogger("jarvis.entities")
_CHANNEL = re.compile(r"UC[A-Za-z0-9_-]{22}\Z")
_PLAYLIST = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{1,127}\Z")


def _text(value, limit=256):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    return value


def _video(row):
    if not isinstance(row, dict):
        return None
    identifier, title = row.get("video_id"), _text(row.get("title"))
    if not isinstance(identifier, str) or not VIDEO_ID.fullmatch(identifier) or not title:
        return None
    attrs = {}
    for source, target in (("channel_name", "channel_name"), ("duration", "duration"), ("published_at", "published_at")):
        value = _text(row.get(source))
        if value: attrs[target] = value
    channel_id = row.get("channel_id")
    if isinstance(channel_id, str) and _CHANNEL.fullmatch(channel_id): attrs["channel_id"] = channel_id
    for source, target in (("views", "views"), ("view_count", "views"), ("likes", "likes"), ("like_count", "likes")):
        value = row.get(source)
        if type(value) is int and 0 <= value <= 10**18: attrs[target] = value
    return ("youtube", "video", identifier, title, attrs)


def _page(url, title, kind="browser_page", rank=None):
    if not isinstance(url, str) or len(url) > 512:
        return None
    try:
        validate_browser_url(url)
        parts = urlsplit(url)
        # URLs with queries/fragments may contain private values and are not stable here.
        if parts.query or parts.fragment:
            return None
    except (ValueError, TypeError):
        return None
    label = _text(title) or _text(parts.hostname)
    if not label:
        return None
    attrs = {"result_rank": rank} if rank is not None else {}
    return ("browser", kind, url, label, attrs)


def _filesystem(tool, raw_path, kind):
    if not isinstance(raw_path, str) or not raw_path or len(raw_path) > 512:
        return None
    boundary = getattr(tool, "boundary", None)
    if boundary is None:
        return None
    try:
        path = Path(raw_path)
        if not path.is_absolute():
            return None
        resolved = boundary.resolve(path, must_exist=True)
        if resolved != path or (kind == "file" and not resolved.is_file()) or (kind == "folder" and not resolved.is_dir()):
            return None
        label = _text(resolved.name) or _text(str(resolved))
        parent = _text(str(resolved.parent))
        if not label: return None
        return ("filesystem", kind, str(resolved), label, {"parent": parent} if parent else {})
    except (OSError, ValueError, TypeError):
        return None


def candidates(tool_name, data, tool=None, arguments=None):
    """Yield only whitelisted structured evidence; never derive IDs from arguments."""
    if not isinstance(data, dict):
        return []
    found = []
    http_status = data.get("http_status")
    navigation_ok = (data.get("status") == "navigated" and not data.get("error")
                     and (http_status is None or (type(http_status) is int and 200 <= http_status < 400)))
    if tool_name == "youtube_search" and data.get("status") == "available" and isinstance(data.get("videos"), list):
        found = [_video(row) for row in data["videos"][:25]]
    elif tool_name == "youtube_channel_latest_video" and data.get("status") in (None, "available"):
        found = [_video(data)]
    elif tool_name == "youtube_open_channel" and data.get("status") in (None, "opened"):
        identifier, title = data.get("channel_id"), _text(data.get("title"))
        if isinstance(identifier, str) and _CHANNEL.fullmatch(identifier) and title and "candidates" not in data:
            found = [("youtube", "channel", identifier, title, {})]
    elif tool_name == "youtube_list_playlists" and data.get("status") in (None, "available") and isinstance(data.get("playlists"), list):
        for row in data["playlists"][:10]:
            if not isinstance(row, dict): continue
            identifier, title = row.get("id"), _text(row.get("title"))
            if isinstance(identifier, str) and _PLAYLIST.fullmatch(identifier) and title:
                found.append(("youtube", "playlist", identifier, title, {}))
    elif tool_name == "youtube_inspect" and data.get("status") == "available":
        evidence = data.get("evidence")
        if isinstance(evidence, dict) and isinstance(evidence.get("metadata"), dict):
            row = evidence["metadata"]
            if evidence.get("video_id") == row.get("video_id"):
                found = [_video(row)]
    elif tool_name == "open_url" and navigation_ok:
        requested = (arguments or {}).get("url", "")
        if isinstance(requested, str) and not urlsplit(requested).query and not urlsplit(requested).fragment:
            found = [_page(data.get("url"), data.get("title"))]
    elif tool_name == "search_web" and navigation_ok and isinstance(data.get("sources"), list):
        for rank, item in enumerate(data["sources"][:25], 1):
            if isinstance(item, dict): found.append(_page(item.get("url"), item.get("text"), "search_result", rank))
    elif tool_name in {"create_file", "create_directory", "read_file", "list_directory"}:
        statuses = {"create_file": "created", "create_directory": "created"}
        if (tool_name in statuses and data.get("status") == statuses[tool_name]) or (tool_name not in statuses and data.get("status") in (None, "available")):
            kind = "folder" if tool_name in {"create_directory", "list_directory"} else "file"
            found = [_filesystem(tool, data.get("path"), kind)]
    return [item for item in found if item is not None]


def register_outcome(state, tool_name: str, arguments, result, execution_status: str,
                     request_id: str, timestamp: datetime, tool=None) -> int:
    """Register successful, validated structured outcomes; return number registered."""
    if (execution_status != "completed" or result.success is not True or not isinstance(result.data, dict)
            or result.error or result.data.get("error")):
        return 0
    count = 0
    for domain, kind, identifier, label, attrs in candidates(tool_name, result.data, tool, arguments):
        try:
            if tool_name in {'youtube_inspect', 'youtube_channel_latest_video'} and kind == 'video':
                state.youtube.references.set_focus('youtube_video', identifier, label, attrs)
            entity = EntityReference(entity_id=str(uuid4()), conversation_id=state.conversation_id,
                entity_type=kind, source_domain=domain, external_id=identifier, label=label,
                attributes=attrs, provenance=EntityProvenance(source_tool=tool_name, operation=tool_name,
                                                              request_id=request_id),
                created_at=timestamp, last_referenced_at=timestamp)
            state.entities.upsert(entity)
            count += 1
        except Exception as exc:
            # Never expose source IDs, paths, titles or exception text to logs.
            _log.warning("entity registration skipped tool=%s error_type=%s", tool_name, type(exc).__name__)
    return count
