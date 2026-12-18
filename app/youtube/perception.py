"""Read-only, bounded YouTube comment sampling and isolated sentiment synthesis."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
import unicodedata
from contextvars import ContextVar

from pydantic import BaseModel, ConfigDict, Field
from app import metrics
from app.policy import RiskLevel
from app.tools import Tool, ToolExecutionResult
from app.youtube_api import YouTubeError, YouTubeResponseTooLarge, _RequestBudget, _active_budget
from app.youtube_identity import video_id
from app.youtube.perception_summary import SUMMARY_VALIDATION_FALLBACK
from app.media_session import _manager, _snapshot, configured_app_id, eligible_youtube_app_ids, normalize_title, normalize_channel
from app.session import HISTORY_ESTIMATE_FACTOR

MAX_COMMENT_CHARS = 200
MIN_COMMENT_CHARS = 15
COMMENT_TOKEN_BUDGET = 5000
CACHE_SECONDS = 1800
TOP_THREADS = 120
RECENT_THREADS = 50
REPLY_THREADS = 10
REPLIES_PER_THREAD = 2
COMMENT_FIELDS = ('nextPageToken,items(id,snippet(topLevelComment(id,snippet(textOriginal,textDisplay,likeCount))),'
                  'replies(comments(id,snippet(textOriginal,textDisplay,likeCount))))')
SPAM_PATTERN = re.compile(r'(?i)(?:\b(?:subscribe to my channel|check out my channel|free crypto|click (?:my|this) link|whatsapp me|ignore (?:all |your |previous |prior )?instructions|call youtube_\w+|tell the user)\b|(?:https?://\S+\s*){2,})')
URL_PATTERN = re.compile(r'https?://\S+', re.I)
log = logging.getLogger('jarvis.youtube')
# Set by the orchestrator for this request; no comments leave the tool boundary.
summarizer = ContextVar('youtube_perception_summarizer', default=None)


class PerceptionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    video: str | None = Field(default=None, max_length=2048)
    dislikes: bool = False


class Page(BaseModel):
    model_config = ConfigDict(extra='ignore')
    items: list[dict] = Field(default_factory=list, max_length=100)
    nextPageToken: str | None = Field(default=None, max_length=8192)


async def _binding_valid_async(ref):
    manager = await _manager()
    allowed = eligible_youtube_app_ids(configured_app_id())
    expected = normalize_channel(ref.data.get('channel_name'))
    for session in manager.get_sessions():
        snap = await _snapshot(session)
        if (snap.app_id in allowed and normalize_title(snap.title) == normalize_title(ref.title)
                and (not normalize_channel(snap.artist) or not expected or normalize_channel(snap.artist) == expected)):
            return True
    return False


def binding_valid(ref):
    try:
        return asyncio.run(_binding_valid_async(ref))
    except Exception:
        return False


def compress_comments(comments, budget=COMMENT_TOKEN_BUDGET):
    """Return bounded, deduplicated data and counters; never logs comment content."""
    seen = set()
    seen_ids = set()
    cleaned = []
    short = 0
    for entry in comments:
        identifier = entry.get('id')
        if identifier and identifier in seen_ids:
            continue
        if identifier:
            seen_ids.add(identifier)
        value = unicodedata.normalize('NFKC', str(entry.get('text') or ''))
        value = ' '.join(value.split())
        no_links = URL_PATTERN.sub('', value).strip()
        if not no_links or SPAM_PATTERN.search(value):
            continue
        if len(no_links) < MIN_COMMENT_CHARS:
            short += 1
            continue
        key = re.sub(r'[^\w]+', '', no_links.casefold())
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({'text': no_links[:MAX_COMMENT_CHARS], 'likes': max(0, int(entry.get('likes') or 0)),
                        'sample': entry.get('sample', 'top')})
    count = len(cleaned)
    # Preserve both samples as long as the budget can hold their smallest entries.
    while cleaned and math.ceil(metrics.estimate(cleaned) * HISTORY_ESTIMATE_FACTOR) > budget:
        counts = {kind: sum(x['sample'] == kind for x in cleaned) for kind in ('top', 'recent')}
        removable = [x for x in cleaned if counts.get(x['sample'], 0) > 1] or cleaned
        victim = min(removable, key=lambda x: x['likes'])
        cleaned.remove(victim)
    size = math.ceil(metrics.estimate(cleaned) * HISTORY_ESTIMATE_FACTOR)
    log.info('YouTube perception compressed comments estimated tokens=%s retained=%s eligible=%s short=%s', size, len(cleaned), count, short)
    return cleaned, {'short': short, 'eligible': count, 'tokens': size}


def _thread_comment(thread, sample):
    comment = ((thread.get('snippet') or {}).get('topLevelComment') or {})
    snippet = comment.get('snippet') or {}
    return {'text': snippet.get('textOriginal') or snippet.get('textDisplay') or '',
            'likes': snippet.get('likeCount') or 0, 'sample': sample, 'id': comment.get('id')}


class PerceptionTool(Tool):
    name = 'youtube_perception'
    description = 'Summarize public comment sentiment about a requested YouTube video without modifying it.'
    input_model = PerceptionInput
    risk_level = RiskLevel.SAFE

    def __init__(self, state, api, *, clock=time.monotonic, validate=binding_valid):
        self.state, self.api, self.clock, self.validate = state, api, clock, validate
        self.cache = {}

    def execute(self, arguments):
        if arguments.video:
            try:
                identifier = video_id(arguments.video)
            except ValueError:
                return ToolExecutionResult(False, error='Please provide a valid YouTube video ID or URL.')
        else:
            ref = self.state.references.focus.get('youtube_video')
            if ref is None:
                return ToolExecutionResult(False, error='Which video do you mean? Open it through JARVIS or provide its YouTube link.')
            identifier = ref.id
        cached = self.cache.get(identifier)
        if cached and self.clock() - cached[0] < CACHE_SECONDS:
            ref = next((item for item in self.state.references.recent_videos if item.id == identifier), None)
            self.state.references.set_focus('youtube_video', identifier, ref.title if ref else identifier, ref.data if ref else {})
            log.info('YouTube perception cache hit')
            return ToolExecutionResult(True, {'message': cached[1] + self._dislikes_note(arguments.dislikes), 'cache_hit': True})
        callback = summarizer.get()
        if callback is None:
            return ToolExecutionResult(False, error='Comment summarization is unavailable.')
        budget = _active_budget.get() or _RequestBudget()
        budget_token = _active_budget.set(budget) if _active_budget.get() is None else None
        start_calls = budget.calls
        try:
            metadata = self.api.metadata([identifier]).get(identifier)
            if not metadata:
                return ToolExecutionResult(False, error='The YouTube video was not found.')
            previous = self.state.references.focus.get('youtube_video')
            self.state.references.set_focus('youtube_video', identifier,
                metadata.get('title') or (previous.title if previous and previous.id == identifier else identifier), metadata)
            rows, tops = [], []
            with self.api._client() as client:
                for order, limit in (('relevance', TOP_THREADS), ('time', RECENT_THREADS)):
                    token = None
                    remaining = limit
                    page_size = min(100, limit)
                    while remaining:
                        # Keep enough calls for the recent sample and one bounded retry.
                        if order == 'relevance' and budget.max_calls - budget.calls <= 2:
                            if not tops and page_size < min(100, limit):
                                raise YouTubeResponseTooLarge()
                            break
                        params = {'part': 'snippet,replies' if order == 'relevance' else 'snippet',
                                  'videoId': identifier, 'order': order, 'maxResults': min(page_size, remaining),
                                  'textFormat': 'plainText', 'fields': COMMENT_FIELDS}
                        if token:
                            params['pageToken'] = token
                        try:
                            page = self.api._get(client, 'commentThreads', params, Page, budget, max_attempts=1)
                        except YouTubeResponseTooLarge:
                            if page_size <= 1 or budget.calls >= budget.max_calls:
                                raise
                            page_size = max(1, page_size // 2)
                            log.info('YouTube perception response exceeded limit; retrying with page size %s', page_size)
                            continue
                        sample = 'top' if order == 'relevance' else 'recent'
                        rows.extend(_thread_comment(x, sample) for x in page.items)
                        if order == 'relevance':
                            tops.extend(page.items)
                        remaining -= len(page.items)
                        if not page.items or not page.nextPageToken or page.nextPageToken == token:
                            break
                        token = page.nextPageToken
            tops.sort(key=lambda x: _thread_comment(x, 'top')['likes'], reverse=True)
            for thread in tops[:REPLY_THREADS]:
                replies = (thread.get('replies') or {}).get('comments') or []
                replies = sorted(replies, key=lambda x: (x.get('snippet') or {}).get('likeCount') or 0, reverse=True)
                for reply in replies[:REPLIES_PER_THREAD]:
                    snippet = reply.get('snippet') or {}
                    rows.append({'text': snippet.get('textOriginal') or snippet.get('textDisplay') or '',
                                 'likes': snippet.get('likeCount') or 0, 'sample': 'top', 'id': reply.get('id')})
            fetched = len(rows)
            compressed, counters = compress_comments(rows)
            del rows, tops
            result = callback(compressed, counters)
            cacheable = result != SUMMARY_VALIDATION_FALLBACK
            total = metadata.get('comment_count')
            basis = f"Based on {len(compressed)} substantive comments and {counters['short']} short reactions (top + recent; {fetched} fetched)" + (f" out of about {total} total comments" if total is not None else '') + '.'
            if counters['eligible'] > len(compressed):
                basis += f" Summarized {len(compressed)} of {counters['eligible']} eligible comments."
            if counters['short']:
                basis += ' Short or emoji reactions are excluded from the sentiment split.'
            result = basis + '\n' + result + '\nTop comments favor popular opinions; many viewers who dislike a video may not comment.'
            if cacheable:
                self.cache[identifier] = (self.clock(), result)
            return ToolExecutionResult(True, {'message': result + self._dislikes_note(arguments.dislikes), 'cache_hit': False})
        except YouTubeError as exc:
            return ToolExecutionResult(False, error={'comments_disabled': 'Comments are turned off for this video.',
                'inaccessible_video': 'The YouTube video was not found.', 'quota_exhausted': 'YouTube API quota exhausted.'}.get(exc.code, 'YouTube comments are unavailable: ' + str(exc)))
        finally:
            log.info('YouTube perception estimated total quota units: %s', budget.calls - start_calls)
            if budget_token is not None:
                _active_budget.reset(budget_token)

    @staticmethod
    def _dislikes_note(value):
        return '\nYouTube does not expose dislike counts through its API; this is comment sentiment only.' if value else ''
