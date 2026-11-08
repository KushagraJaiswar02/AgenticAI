"""Read-only channel and playlist operations on the bounded YouTube client."""
import logging
import re

from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.youtube_api import YouTubeError, _RequestBudget, _active_budget

log = logging.getLogger("jarvis.youtube")
CHANNEL = re.compile(r"UC[A-Za-z0-9_-]{22}\Z")
PLAYLIST = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{1,127}\Z")


class Page(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[dict] = Field(max_length=50)
    nextPageToken: str | None = Field(default=None, max_length=1024)


class HandlePage(Page):
    @model_validator(mode="before")
    @classmethod
    def normalize_empty_result(cls, value):
        if isinstance(value, dict) and "items" not in value:
            info = value.get("pageInfo")
            if (value.get("kind") == "youtube#channelListResponse" and isinstance(info, dict)
                    and type(info.get("totalResults")) is int and info["totalResults"] == 0):
                return {**value, "items": []}
        return value


class YouTubeService:
    def __init__(self, api):
        self.api = api

    def get(self, endpoint, params, budget):
        with self.api._client() as client:
            schema = HandlePage if endpoint == "channels" and "forHandle" in params else Page
            return self.api._get(client, endpoint, params, schema, budget)

    def resolve(self, name):
        budget = _active_budget.get() or _RequestBudget()
        name = name.strip()
        if CHANNEL.fullmatch(name):
            page = self.get("channels", {"part": "snippet,contentDetails", "id": name}, budget)
            candidates = page.items
        else:
            candidates = []
            if name.startswith("@") or not any(char.isspace() for char in name):
                handle = name if name.startswith("@") else "@" + name
                page = self.get("channels", {"part": "snippet,contentDetails", "forHandle": handle}, budget)
                candidates = page.items
                if not candidates and name.startswith("@"):
                    raise YouTubeError("not_found", f"Channel not found: {name}")
            if not candidates:
                page = self.get("search", {"part": "snippet", "type": "channel", "q": name.lstrip("@"), "maxResults": 10}, budget)
                ids = list(dict.fromkeys(item.get("snippet", {}).get("channelId") for item in page.items
                    if isinstance(item.get("snippet"), dict) and isinstance(item["snippet"].get("channelId"), str)
                    and CHANNEL.fullmatch(item["snippet"]["channelId"])))
                if not ids:
                    raise YouTubeError("not_found", "No matching YouTube channel found.")
                details = self.get("channels", {"part": "snippet,contentDetails,statistics", "id": ",".join(ids)}, budget)
                by_id = {item.get("id"): item for item in details.items if isinstance(item.get("id"), str)}
                candidates = [by_id[identifier] for identifier in ids if identifier in by_id]
        candidates = [item for item in candidates if isinstance(item.get("id"), str) and CHANNEL.fullmatch(item["id"]) and isinstance(item.get("snippet"), dict)]
        if not candidates:
            raise YouTubeError("not_found", "No matching YouTube channel found.")
        if len(candidates) > 1:
            choices = []
            for index, item in enumerate(candidates, 1):
                snippet = item["snippet"]
                stats = item.get("statistics") or {}
                count = stats.get("subscriberCount") if isinstance(stats, dict) else None
                choices.append({"number": index, "channel_id": item["id"], "title": str(snippet.get("title") or ""),
                                "handle": snippet.get("customUrl"), "subscribers": int(count) if isinstance(count, str) and count.isascii() and count.isdigit() and len(count) <= 20 else None})
            return {"candidates": choices, "message": "Multiple channels found. Ask which one, then call youtube_open_channel with candidate_ref."}
        item = candidates[0]
        uploads = item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")
        if not CHANNEL.fullmatch(str(item.get("id", ""))) or not PLAYLIST.fullmatch(str(uploads)):
            raise YouTubeError("invalid_response", "YouTube returned invalid channel data.")
        return {"channel_id": item["id"], "title": str(item.get("snippet", {}).get("title", "")), "uploads": uploads}

    def latest(self, uploads):
        budget = _active_budget.get() or _RequestBudget()
        page = self.get("playlistItems", {"part": "contentDetails", "playlistId": uploads, "maxResults": 1}, budget)
        if not page.items:
            raise YouTubeError("no_videos", "This channel has no available videos.")
        identifier = page.items[0].get("contentDetails", {}).get("videoId", "")
        from app.youtube_identity import VIDEO_ID
        if not VIDEO_ID.fullmatch(identifier):
            raise YouTubeError("invalid_response", "YouTube returned an invalid video ID.")
        # Use the same request budget for the existing metadata operation.
        token = _active_budget.set(budget)
        try:
            metadata = self.api.metadata([identifier]).get(identifier)
        finally:
            _active_budget.reset(token)
        if not metadata:
            raise YouTubeError("no_videos", "Latest video metadata is unavailable.")
        duration = metadata.get("duration") or ""
        match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration)
        seconds = sum(int(v or 0) * scale for v, scale in zip(match.groups(), (3600, 60, 1))) if match else None
        return {"video_id": identifier, "title": metadata.get("title"), "published_at": metadata.get("published_at"), "duration": duration, "views": metadata.get("view_count"), "likes": metadata.get("like_count"), "description_excerpt": (metadata.get("description") or "")[:1000], "looks_like_short": seconds <= 60 if seconds is not None else None}

    def playlists(self, channel, page_token=None):
        budget = _active_budget.get() or _RequestBudget()
        items, tokens, token = [], set(), page_token
        # Permit up to ten playlist pages while retaining the shared per-turn deadline and attempt accounting.
        budget.max_calls = max(budget.max_calls, budget.calls + 10)
        for _ in range(10):
            params = {"part": "snippet,contentDetails", "channelId": channel, "maxResults": 50}
            if token:
                params["pageToken"] = token
            page = self.get("playlists", params, budget)
            for item in page.items:
                identifier = item.get("id", "")
                if isinstance(identifier, str) and PLAYLIST.fullmatch(identifier):
                    items.append({"id": identifier, "title": str(item.get("snippet", {}).get("title", "")), "video_count": item.get("contentDetails", {}).get("itemCount")})
            token = page.nextPageToken
            if not token or token in tokens:
                break
            tokens.add(token)
        return items, token

    def first_video(self, playlist):
        from app.youtube_identity import VIDEO_ID
        page = self.get("playlistItems", {"part": "contentDetails", "playlistId": playlist, "maxResults": 1}, _active_budget.get() or _RequestBudget())
        if not page.items:
            raise YouTubeError("no_videos", "This playlist has no available videos.")
        identifier = page.items[0].get("contentDetails", {}).get("videoId", "")
        if not isinstance(identifier, str) or not VIDEO_ID.fullmatch(identifier):
            raise YouTubeError("invalid_response", "YouTube returned an invalid video ID.")
        return identifier
