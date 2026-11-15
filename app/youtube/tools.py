"""Provider-callable YouTube channel tools."""
import html
import os
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.tools import Tool, ToolExecutionResult
from app.policy import RiskLevel
from app.youtube_api import YouTubeError

OpenIn = Literal["app", "brave"]


class ChannelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handle_or_name: str | None = Field(default=None, min_length=1, max_length=100, description="Channel name or @handle for a new lookup; omit when using channel_id or candidate_ref.")
    channel_id: str | None = Field(default=None, pattern=r"^UC[A-Za-z0-9_-]{22}$", description="Exact channel ID, when known.")
    candidate_ref: str | int | None = Field(default=None, description="One-based candidate number or ordinal from the last ambiguous channel result.")
    open_in: OpenIn = Field(default="app", description="Use brave only if the user explicitly requests Brave or the browser; otherwise omit.")
    resolve_only: bool = Field(default=False, description="Resolve channel context without opening a window when another requested operation follows.")


class PlaylistInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: str = "current"
    next_page: bool = False
    query: str | None = Field(default=None, max_length=200, description="Words to match in playlist titles; use one call to find a playlist by name.")


class CurrentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: str = "current"


class BaseYouTubeTool(Tool):
    def __init__(self, service, state):
        self.service, self.state = service, state

    def fail(self, error):
        return ToolExecutionResult(False, {"status": error.code}, error=str(error))

    def current(self, channel):
        if channel != "current":
            result = self.service.resolve(channel.strip())
            if "candidates" in result:
                raise YouTubeError("ambiguous_channel", "Multiple channels match. Please specify a handle or channel ID.")
            self.state.set_channel(result["channel_id"], result["title"], result["uploads"])
        elif not self.state.current():
            raise YouTubeError("missing_context", "Which channel do you mean? Specify a channel first.")
        self.state.touch()


class LatestTool(BaseYouTubeTool):
    name = "youtube_channel_latest_video"
    description = "Get metadata for the current channel's latest upload, including Shorts. Use for latest video details, not its content or transcript. Example: their latest video -> no arguments."
    input_model = CurrentInput

    def execute(self, arguments):
        try:
            self.current(arguments.channel)
            self.state.last_videos.clear()
            video = self.service.latest(self.state.uploads_playlist_id)
            self.state.last_videos = [(video["video_id"], video.get("title") or "")]
            return ToolExecutionResult(True, video)
        except YouTubeError as error:
            return self.fail(error)


class PlaylistsTool(BaseYouTubeTool):
    name = "youtube_list_playlists"
    description = "List the current channel playlists. To find a playlist by name, call once with query; do not page repeatedly. Use next_page only when the user asks for more matches. Do not play a playlist. Example: playlist for Mortuary Assistant -> query Mortuary Assistant."
    input_model = PlaylistInput

    def execute(self, arguments):
        try:
            self.current(arguments.channel)
            if self.state.playlist_cache is None:
                items, token = self.service.playlists(self.state.current_channel_id)
                self.state.playlist_cache = [(item["id"], item["title"], item["video_count"]) for item in items]
                self.state.playlist_truncated = bool(token)
            query = self.state.playlist_query if arguments.query is None and arguments.next_page else (arguments.query or "").strip().casefold()
            if not arguments.next_page or query != self.state.playlist_query:
                self.state.playlist_offset = 0
            self.state.playlist_query = query
            tokens = query.split()
            matched = [item for item in self.state.playlist_cache if all(token in item[1].casefold() for token in tokens)]
            offset = self.state.playlist_offset
            shown = matched[offset:offset + 10]
            self.state.playlist_offset = offset + len(shown)
            self.state.last_playlists = [(identifier, title) for identifier, title, count in shown]
            remaining = len(matched) - self.state.playlist_offset
            message = (f"{remaining} more matches available." if remaining else ("Playlists listed." if shown else "No matching playlists."))
            if self.state.playlist_truncated:
                message += " Results are limited to the first 10 API pages; more may exist."
            return ToolExecutionResult(True, {"playlists": [{"number": i, "id": identifier, "title": title, "video_count": count} for i, (identifier, title, count) in enumerate(shown, 1)], "total_matches": len(matched), "message": message, "has_more": remaining > 0, "truncated": self.state.playlist_truncated})
        except YouTubeError as error:
            return self.fail(error)

class PlayInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["video", "playlist"] = Field(description="Whether the requested item is a video or a playlist.")
    ref: str | int = Field(description="Video or playlist ID, latest, or a one-based listing number.")
    open_in: OpenIn = Field(default="app", description="Use brave only if the user explicitly requests Brave or the browser; otherwise omit.")


def _open(url, open_in, *, tool_name, video=False, installed=False):
    from app.youtube.launcher import launch
    chosen = open_in or "app"
    try:
        if installed and chosen == "app":
            launch(url, chosen, tool_name=tool_name, installed=True)
        else:
            launch(url, chosen, tool_name=tool_name)
    except OSError as error:
        return ToolExecutionResult(False, error=f"Could not open requested destination: {error}")
    label = "YouTube app window" if chosen == "app" else "Brave"
    message = f"Opened in {label}" + ("; playback should start automatically." if video else ".")
    return ToolExecutionResult(True, {"message": message})


class OpenChannelTool(BaseYouTubeTool):
    name = "youtube_open_channel"
    description = "Open a YouTube channel: provide exactly one of handle_or_name, channel_id, or candidate_ref. After an ambiguous channel result, ask which candidate and call youtube_open_channel again with candidate_ref (e.g. 1 or second one), never youtube_play. Set open_in to brave only if the user explicitly requests Brave or the browser; otherwise omit open_in. Do not use web search. Example: open xyz channel -> handle_or_name xyz."
    input_model = ChannelInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments):
        from app.youtube.launcher import channel_url
        try:
            supplied = sum(value is not None for value in (arguments.handle_or_name, arguments.channel_id, arguments.candidate_ref))
            if supplied != 1:
                return ToolExecutionResult(False, error="Provide exactly one channel name, channel ID, or candidate number.")
            if arguments.candidate_ref is not None:
                if not self.state.last_channel_candidates or self.state.turn - self.state.candidates_updated_at > 10:
                    return ToolExecutionResult(False, error="Channel candidates are missing or stale. Which channel should I open?")
                ref = str(arguments.candidate_ref).strip().lower().removeprefix("the ")
                ordinals = {"first": 1, "first one": 1, "1st": 1, "1st one": 1,
                            "second": 2, "second one": 2, "2nd": 2, "2nd one": 2,
                            "third": 3, "third one": 3, "3rd": 3, "3rd one": 3}
                number = int(ref) if ref.isascii() and ref.isdigit() else ordinals.get(ref, 0)
                if not 1 <= number <= len(self.state.last_channel_candidates):
                    return ToolExecutionResult(False, error="That candidate number is out of range. Which channel should I open?")
                identifier = self.state.last_channel_candidates[number - 1][0]
            else:
                identifier = arguments.channel_id or arguments.handle_or_name.strip()
                self.state.last_channel_candidates.clear()
            channel = self.service.resolve(identifier)
            if "candidates" in channel:
                self.state.last_channel_candidates = [(item["channel_id"], item.get("title") or "", item.get("handle")) for item in channel["candidates"]]
                self.state.candidates_updated_at = self.state.turn
                return ToolExecutionResult(True, channel)
            if arguments.resolve_only:
                self.state.set_channel(channel["channel_id"], channel["title"], channel["uploads"])
                return ToolExecutionResult(True, {"status": "resolved", "channel_id": channel["channel_id"], "title": channel["title"]})
            result = _open(channel_url(channel["channel_id"]), arguments.open_in, tool_name=self.name)
            if result.success:
                self.state.set_channel(channel["channel_id"], channel["title"], channel["uploads"])
                result.data.update({"channel_id": channel["channel_id"], "title": channel["title"]})
            return result
        except YouTubeError as error:
            return self.fail(error)


class PlayTool(BaseYouTubeTool):
    name = "youtube_play"
    description = "Open a video or playlist using kind=video or kind=playlist and ref (video title/search terms, ID, latest, or a one-based listing position). For a named song or video, pass its title as ref; the tool searches YouTube. Set open_in to brave only if the user explicitly asks for Brave or the browser; otherwise omit open_in. Ask if ambiguous; do not promise playback control. Example: play the second playlist -> kind playlist, ref 2."
    input_model = PlayInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments):
        from app.youtube.launcher import video_url
        from app.youtube_identity import VIDEO_ID, video_id
        from app.reference_store import normalize_video_name
        import logging
        from app.youtube.service import PLAYLIST
        ref = str(arguments.ref).strip().lower()
        ordinals = {"first": "1", "first one": "1", "second": "2", "second one": "2", "third": "3", "third one": "3"}
        ref = ordinals.get(ref.removeprefix("the "), ref)
        values = self.state.last_videos if arguments.kind == "video" else self.state.last_playlists
        try:
            explicit_id = video_id(str(arguments.ref).strip()) if arguments.kind == 'video' else None
        except ValueError:
            explicit_id = None
        if ref == "latest" and arguments.kind != "video":
            return ToolExecutionResult(False, error="Which playlist do you mean? Specify a number or ID.")
        if explicit_id:
            identifier = explicit_id
        elif arguments.kind == 'video' and ref in {'it', 'this', 'that', 'this video', 'that video'} and self.state.references.focus.get('youtube_video'):
            identifier = self.state.references.focus['youtube_video'].id
        elif arguments.kind == 'video' and ref in {'it', 'this', 'that', 'this video', 'that video'}:
            return ToolExecutionResult(False, error='Which video do you mean?')
        elif ref in {"latest", "that", "that playlist", "that video"} or ref.isdigit():
            if not self.state.current():
                return ToolExecutionResult(False, error="Which channel and item do you mean? The YouTube context is missing or stale.")
            index = int(ref) - 1 if ref.isdigit() else 0
            if index < 0 or index >= len(values) or (ref.startswith("that") and len(values) != 1):
                return ToolExecutionResult(False, error="Which video or playlist do you mean? Please specify an item.")
            identifier = values[index][0]
            self.state.touch()
        else:
            identifier = str(arguments.ref)
        try:
            found_title = None
            channel_name = None
            channel_id = None
            if arguments.kind == "video":
                try:
                    identifier = video_id(identifier)
                except ValueError:
                    pass
                if not VIDEO_ID.fullmatch(identifier):
                    import re
                    query = identifier.strip()
                    if not query or len(query) > 300 or re.search(r"[\x00-\x1f\x7f]", query) or re.match(r"(?i)^(?:https?://|www\.|youtube\.com/|youtu\.be/|file:|javascript:|--)", query):
                        raise ValueError("Provide a video title or a valid YouTube video ID")
                    matches = self.state.references.find_recent_videos(query)
                    if len(matches) > 1:
                        candidates = [{'id': item.id, 'title': item.title, 'app': item.data.get('channel_name') or 'YouTube'} for item in matches]
                        message = 'Which video do you mean?\n' + '\n'.join(f"{i}. {item['title']} ({item['app']})" for i, item in enumerate(candidates, 1))
                        return ToolExecutionResult(True, {'status': 'needs_choice', 'missing_slot': 'ref', 'candidates': candidates, 'message': message})
                    cached = self.state.references.video_search_cache.get(normalize_video_name(query))
                    if matches or cached:
                        if cached and not matches:
                            logging.getLogger('jarvis.youtube').info('YouTube video search cache hit')
                        chosen = matches[0] if matches else next((item for item in self.state.references.recent_videos if item.id == cached), None)
                        identifier = matches[0].id if matches else cached
                        found_title = chosen.title if chosen else None
                        channel_name = chosen.data.get('channel_name') if chosen else None
                        channel_id = chosen.data.get('channel_id') if chosen else None
                        results = []
                    else:
                        results = self.service.api.search(query, limit=5).get("videos", [])
                    if not matches and not cached:
                        if not results:
                            return ToolExecutionResult(False, error=f"No YouTube videos found for '{query}'.")
                        first = results[0]
                        identifier = first.get("video_id", "")
                        if not isinstance(identifier, str) or not VIDEO_ID.fullmatch(identifier):
                            raise YouTubeError("invalid_response", "YouTube returned an invalid video ID.")
                        found_title = html.unescape(str(first.get("title") or "YouTube search result"))
                        channel_name = html.unescape(str(first.get('channel_name') or ''))
                        channel_id = first.get('channel_id')
                    from app.youtube.discover import label_play_results
                    labeler = label_play_results.get()
                    if labeler:
                        candidates = [
                            {'id': item['video_id'], 'title': str(item.get('title') or '')[:300],
                             'description': str(item.get('description') or '')[:500]}
                            for item in results if VIDEO_ID.fullmatch(str(item.get('video_id') or ''))
                        ] or [{'id': identifier, 'title': found_title or '', 'description': ''}]
                        labels = labeler(candidates)
                        for item in candidates:
                            label = 'match' if labels.get(item['id']) == 'match' else 'no-match'
                            logging.getLogger('jarvis.youtube').info('YouTube play candidate id=%s label=%s', item['id'], label)
                        if labels.get(identifier) != 'match':
                            from app.youtube_tools import _display
                            title = _display(found_title or identifier)
                            return ToolExecutionResult(True, {
                                'status': 'needs_choice', 'missing_slot': '__play_offer',
                                'candidates': [{'id': identifier, 'title': title}],
                                'message': f"I couldn't find that. Closest result: {title}. Want me to play it?",
                            })
                    if results:
                        self.state.references.video_search_cache[normalize_video_name(query)] = identifier
                url = video_url(identifier)
            else:
                if not PLAYLIST.fullmatch(identifier):
                    raise ValueError("Invalid playlist ID")
                first = self.service.first_video(identifier)
                url = video_url(first, identifier)
            if arguments.kind == 'video':
                from app.media_session import configured_app_id, verify_launch, STANDALONE_YOUTUBE_APP_ID
                try:
                    app_id = 'Brave' if arguments.open_in == 'brave' else STANDALONE_YOUTUBE_APP_ID
                except Exception:
                    app_id = None
            result = _open(url, arguments.open_in, tool_name=self.name, video=True)
            if result.success and arguments.kind == 'playlist':
                title = next((t for ident, t in values if ident == identifier), None) or identifier
                self.state.references.set_focus('youtube_playlist', identifier, title, {})
            if result.success and arguments.kind == "video":
                self.state.references.clear('youtube_video')
                self.state.playback_destination = arguments.open_in or "app"
                self.state.playback_title = found_title or next((t for vid, t in values if vid == identifier), None)
                self.state.references.set_focus('youtube_video', identifier, self.state.playback_title or identifier,
                                                {'channel_id': channel_id, 'channel_name': channel_name,
                                                 'destination': arguments.open_in or 'app'})
                if found_title:
                    result.data["title"] = found_title
                # The installed app ignores video URLs, so its current ID is unknown.
                self.state.playback_video_id = identifier if arguments.open_in == "brave" else None
            if result.success and arguments.kind == "video":
                try:
                    title = self.state.playback_title or ''
                    metadata = self.service.api.metadata([identifier]).get(identifier) or {}
                    if metadata.get('video_id') != identifier or not metadata.get('title'):
                        raise ValueError('Video metadata unavailable')
                    title = html.unescape(str(metadata['title']))
                    channel_name = html.unescape(str(metadata.get('channel_name') or ''))
                    channel_id = metadata.get('channel_id')
                    self.state.playback_title = title
                    self.state.references.set_focus('youtube_video', identifier, title,
                        {'app_id': app_id, 'channel_id': channel_id, 'channel_name': channel_name,
                         'duration': metadata.get('duration'), 'destination': arguments.open_in or 'app'})
                    timeout = float(os.getenv('JARVIS_MEDIA_VERIFY_SECONDS', '8'))
                    if not 0 <= timeout <= 30:
                        timeout = 8
                    verification = verify_launch(app_id, title, channel_name, None, timeout=timeout)
                except Exception:
                    verification = None
                if verification and verification.outcome == 'verified':
                    self.state.references.bind('youtube_video', identifier, title,
                                               {'app_id': app_id, 'channel_id': channel_id, 'channel_name': channel_name,
                                                'duration': metadata.get('duration'),
                                                'destination': arguments.open_in or 'app'}, verified=True)
                result.data['verification_checks'] = (verification.checks or {}) if verification else {}
                if verification and verification.outcome == 'verified':
                    result.data['message'] = f'Launched and playing: {title}'
                else:
                    result.data['message'] = "Launched, but couldn't confirm playback" + (f': {verification.reason}' if verification else '')
            return result
        except (YouTubeError, ValueError) as error:
            return ToolExecutionResult(False, error=str(error))
