"""Explicit, user-requested YouTube rating changes."""
from __future__ import annotations

import logging
import unicodedata
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.policy import RiskLevel
from app.tools import Tool, ToolExecutionResult
from app.youtube.oauth import credentials, YouTubeAuthError
from app.youtube.write_verification import verify_write_target
from app.youtube_identity import video_id
from app.youtube_api import YouTubeError

log = logging.getLogger('jarvis.youtube')
BASE = 'https://www.googleapis.com/youtube/v3/'


def _label(value, fallback, limit):
    clean = ''.join(c if not unicodedata.category(c).startswith('C') else ' ' for c in str(value or fallback))
    return ' '.join(clean.split())[:limit]


class RatingInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    video: str | None = Field(default=None, max_length=2048)


def _error(response):
    try:
        info = response.json().get('error', {}).get('errors', [])
        reasons = {item.get('reason') for item in info if isinstance(item, dict)}
    except (ValueError, AttributeError, TypeError):
        reasons = set()
    if response.status_code == 401:
        return 'YouTube write access expired, run jarvis youtube auth.'
    if response.status_code == 429 or reasons & {'quotaExceeded', 'dailyLimitExceeded', 'rateLimitExceeded'}:
        return 'YouTube quota or rate limit reached; try again later.'
    if response.status_code == 404 or 'videoNotFound' in reasons:
        return 'The YouTube video was not found.'
    if 'videoRatingDisabled' in reasons:
        return 'Ratings are disabled for this video.'
    if response.status_code == 403:
        return 'YouTube did not permit this rating; check account access and video settings.'
    return f'YouTube rating request failed (HTTP {response.status_code}).'


class RatingTool(Tool):
    input_model = RatingInput
    risk_level = RiskLevel.LOW
    rating: Literal['like', 'dislike', 'none']
    def __init__(self, state, api, *, auth=credentials, client_factory=None, verify=verify_write_target):
        self.state, self.api, self.auth, self.verify = state, api, auth, verify
        self.client_factory = client_factory or (lambda: httpx.Client(timeout=15, trust_env=False, follow_redirects=False))

    def execute(self, arguments):
        try:
            explicit = bool(arguments.video)
            refs = self.state.references.slots.get('youtube_video', [])
            if explicit:
                try:
                    identifier = video_id(arguments.video)
                except ValueError:
                    return ToolExecutionResult(False, error='Provide a valid YouTube video ID or URL.')
                binding = None
            elif len(refs) == 1:
                binding, identifier = refs[0], refs[0].id
            else:
                return ToolExecutionResult(False, error='Which video should I rate? Open one first or provide its YouTube link.')
            creds = self.auth()
            metadata = self.api.metadata([identifier]).get(identifier)
            if not metadata or metadata.get('video_id') != identifier:
                return ToolExecutionResult(False, error='The YouTube video was not found or its metadata is unavailable.')
            title = _label(metadata.get('title'), 'Untitled', 300)
            channel = _label(metadata.get('channel_name'), 'Unknown channel', 200)
            with self.client_factory() as client:
                if binding is not None:
                    check = self.verify(binding, self.api)
                    if not check.get('ok'):
                        return ToolExecutionResult(False, error=check.get('message') or 'Could not verify the video target.')
                log.info('YouTube API videos.rate estimated quota units: 50')
                response = client.post(BASE + 'videos/rate', params={'id': identifier, 'rating': self.rating}, headers={'Authorization': 'Bearer ' + creds.token})
                if not 200 <= response.status_code < 300:
                    return ToolExecutionResult(False, error=_error(response))
                log.info('YouTube API videos.getRating estimated quota units: 1')
                try:
                    check_response = client.get(BASE + 'videos/getRating', params={'id': identifier}, headers={'Authorization': 'Bearer ' + creds.token})
                    if not 200 <= check_response.status_code < 300:
                        return ToolExecutionResult(False, error='Rating request was sent, but confirmation failed: ' + _error(check_response))
                    items = check_response.json().get('items', [])
                    confirmed = next((item.get('rating') for item in items if item.get('videoId') == identifier), None)
                except (httpx.HTTPError, ValueError, TypeError, AttributeError):
                    return ToolExecutionResult(False, error='Rating request was sent, but its result could not be confirmed.')
                if confirmed != self.rating:
                    return ToolExecutionResult(False, error=f'Rating confirmation mismatch: requested {self.rating}, observed {confirmed or "unavailable"}.')
            verb = {'like': 'Liked', 'dislike': 'Disliked', 'none': 'Rating cleared'}[self.rating]
            return ToolExecutionResult(True, {'status': 'confirmed', 'rating': confirmed, 'message': f'{verb}: {title} ({channel})'})
        except YouTubeAuthError as exc:
            return ToolExecutionResult(False, error=str(exc))
        except YouTubeError as exc:
            return ToolExecutionResult(False, error='YouTube metadata is unavailable: ' + str(exc))
        except httpx.HTTPError:
            return ToolExecutionResult(False, error='YouTube rating connection failed; the rating change could not be confirmed.')


class LikeTool(RatingTool):
    name, rating, description = 'youtube_like', 'like', 'Like the explicitly requested YouTube video.'


class DislikeTool(RatingTool):
    name, rating, description = 'youtube_dislike', 'dislike', 'Dislike the explicitly requested YouTube video.'


class ClearRatingTool(RatingTool):
    name, rating, description = 'youtube_clear_rating', 'none', 'Clear the explicitly requested YouTube video rating.'
