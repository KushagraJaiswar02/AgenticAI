"""Bounded mixed-type learning-resource discovery using one search request."""
from __future__ import annotations

import copy
import html
import logging
import os
import re
import time
from contextvars import ContextVar

from pydantic import BaseModel, ConfigDict, Field
from app.policy import RiskLevel
from app.tools import Tool, ToolExecutionResult
from app.youtube_api import YouTubeError, _RequestBudget, _active_budget
from app.youtube.service import CHANNEL, PLAYLIST
from app.youtube.write_verification import duration_seconds
from app.youtube_identity import VIDEO_ID

MIN_VIDEO_SECONDS = 240
MIN_CHANNEL_SUBSCRIBERS = 1000
CACHE_SECONDS = 1800
label_results = ContextVar('youtube_discover_labeler', default=None)
label_play_results = ContextVar('youtube_play_labeler', default=None)
log = logging.getLogger('jarvis.youtube')


class Page(BaseModel):
    model_config = ConfigDict(extra='ignore')
    items: list[dict] = Field(default_factory=list, max_length=50)


class DiscoveryInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=300)
    playlist_id: str | None = Field(default=None, max_length=128)


class DiscoverTool(Tool):
    name = 'youtube_discover'
    description = 'Find learning videos, playlists and channels without opening or playing anything.'
    input_model = DiscoveryInput
    risk_level = RiskLevel.SAFE

    def __init__(self, api, *, clock=time.monotonic, language=None):
        self.api, self.clock = api, clock
        value = language or os.getenv('JARVIS_YOUTUBE_DISCOVER_LANGUAGE', 'en')
        self.language = value if re.fullmatch(r'[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})?', value) else 'en'
        self.cache = {}

    def execute(self, arguments):
        if arguments.playlist_id:
            return self._playlist(arguments.playlist_id)
        key = self._cache_key(arguments.query)
        cached = self.cache.get(key)
        if cached and self.clock() - cached[0] < CACHE_SECONDS:
            log.info('YouTube discovery cache hit')
            return ToolExecutionResult(True, {**copy.deepcopy(cached[1]), 'cache_hit': True})
        try:
            budget = _active_budget.get() or _RequestBudget()
            with self.api._client() as client:
                search_query = arguments.query[:291].rstrip() + ' tutorial'
                page = self.api._get(client, 'search', {'part': 'snippet', 'type': 'video,playlist,channel',
                    'q': search_query, 'maxResults': 25, 'relevanceLanguage': self.language}, Page, budget, max_attempts=1)
                groups = {'video': [], 'playlist': [], 'channel': []}
                seen = set()
                for item in page.items:
                    ident = item.get('id') or {}
                    snippet = item.get('snippet') or {}
                    if not isinstance(ident, dict) or not isinstance(snippet, dict):
                        continue
                    for kind, field, pattern in (('video', 'videoId', VIDEO_ID), ('playlist', 'playlistId', PLAYLIST), ('channel', 'channelId', CHANNEL)):
                        value = ident.get(field)
                        if isinstance(value, str) and pattern.fullmatch(value) and (kind, value) not in seen:
                            seen.add((kind, value))
                            groups[kind].append({'type': kind, 'id': value, 'title': html.unescape(str(snippet.get('title') or ''))[:300],
                                'channel': html.unescape(str(snippet.get('channelTitle') or ''))[:200],
                                'description': html.unescape(str(snippet.get('description') or ''))[:500]})
                details = {}
                for kind, endpoint, parts in (('video', 'videos', 'snippet,contentDetails,statistics'),
                                               ('playlist', 'playlists', 'contentDetails'),
                                               ('channel', 'channels', 'statistics')):
                    ids = [x['id'] for x in groups[kind]]
                    if ids:
                        enriched = self.api._get(client, endpoint, {'part': parts, 'id': ','.join(ids), 'maxResults': 50}, Page, budget)
                        details[kind] = {x.get('id'): x for x in enriched.items if isinstance(x.get('id'), str)}
                output = {'videos': [], 'playlists': [], 'channels': []}
                for item in groups['video']:
                    data = details.get('video', {}).get(item['id'], {})
                    content = data.get('contentDetails') or {}
                    snippet = data.get('snippet') or {}
                    stats = data.get('statistics') or {}
                    if not all(isinstance(x, dict) for x in (content, snippet, stats)):
                        continue
                    duration = content.get('duration')
                    seconds = duration_seconds(duration)
                    if seconds is None or seconds < MIN_VIDEO_SECONDS or content.get('isShort') is True or data.get('isShort') is True or re.search(r'(?i)(?:^|\W)#shorts\b', item['title']):
                        continue
                    item.update(duration=duration, duration_seconds=seconds, views=_int(stats.get('viewCount')),
                                published_at=snippet.get('publishedAt'))
                    output['videos'].append(item)
                for item in groups['playlist']:
                    content = details.get('playlist', {}).get(item['id'], {}).get('contentDetails') or {}
                    if isinstance(content, dict) and type(content.get('itemCount')) is int:
                        item['video_count'] = content['itemCount']
                        output['playlists'].append(item)
                for item in groups['channel']:
                    stats = details.get('channel', {}).get(item['id'], {}).get('statistics') or {}
                    subscribers = _int(stats.get('subscriberCount')) if isinstance(stats, dict) else None
                    if subscribers is not None and subscribers >= MIN_CHANNEL_SUBSCRIBERS:
                        item['subscribers'] = subscribers
                        output['channels'].append(item)
                for key_name, limit in (('videos', 5), ('playlists', 3), ('channels', 3)):
                    output[key_name] = output[key_name][:limit]
                items = [item for group in output.values() for item in group]
                eligible = {item['id'] for item in items}
                for group in groups.values():
                    for item in group:
                        log.info("YouTube discovery candidate id=%s type=%s label=%s", item['id'],
                                 item['type'], 'match' if item['id'] in eligible else 'no-match')
                for index, item in enumerate(items, 1):
                    item['number'] = index
                labeler = label_results.get()
                if labeler and items:
                    try:
                        labels = labeler(copy.deepcopy(items))
                        if isinstance(labels, dict):
                            for item in items:
                                label = labels.get(item['id'])
                                if label in {'intro', 'deep dive', 'course', 'other'}:
                                    item['label'] = label
                    except Exception:
                        log.warning('YouTube discovery labeling unavailable')
                result = {'status': 'available', 'query': arguments.query, **output, 'cache_hit': False}
                self.cache = {k: v for k, v in self.cache.items() if self.clock() - v[0] < CACHE_SECONDS}
                if len(self.cache) >= 64:
                    self.cache.pop(next(iter(self.cache)))
                if items:
                    self.cache[key] = (self.clock(), copy.deepcopy(result))
                return ToolExecutionResult(True, result)
        except YouTubeError as exc:
            return ToolExecutionResult(False, {'status': exc.code}, error=str(exc))

    def _cache_key(self, query):
        return (' '.join(query.casefold().split()), self.language)

    def discard_cached(self, query):
        self.cache.pop(self._cache_key(query), None)

    def _playlist(self, identifier):
        if not PLAYLIST.fullmatch(identifier):
            return ToolExecutionResult(False, error='Invalid playlist ID.')
        try:
            budget = _active_budget.get() or _RequestBudget()
            with self.api._client() as client:
                page = self.api._get(client, 'playlistItems', {'part': 'snippet,contentDetails', 'playlistId': identifier, 'maxResults': 25}, Page, budget)
            items = []
            for entry in page.items:
                snippet, content = entry.get('snippet') or {}, entry.get('contentDetails') or {}
                if not isinstance(snippet, dict) or not isinstance(content, dict):
                    continue
                vid = content.get('videoId')
                if isinstance(vid, str) and VIDEO_ID.fullmatch(vid):
                    items.append({'id': vid, 'title': str(snippet.get('title') or 'Untitled')[:300]})
            return ToolExecutionResult(True, {'status': 'playlist', 'items': items})
        except YouTubeError as exc:
            return ToolExecutionResult(False, {'status': exc.code}, error=str(exc))


def _int(value):
    return int(value) if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 20 else value if type(value) is int and value >= 0 else None
