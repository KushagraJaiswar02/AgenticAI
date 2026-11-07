"""Provider-callable YouTube channel tools."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.tools import Tool, ToolExecutionResult
from app.policy import RiskLevel
from app.youtube_api import YouTubeError


class ChannelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handle_or_name: str | None = Field(default=None, min_length=1, max_length=100, description="Channel name or @handle for a new lookup; omit when using channel_id or candidate_ref.")
    channel_id: str | None = Field(default=None, pattern=r"^UC[A-Za-z0-9_-]{22}$", description="Exact channel ID, when known.")
    candidate_ref: str | int | None = Field(default=None, description="One-based candidate number or ordinal from the last ambiguous channel result.")
    target: Literal["app", "brave"] | None = None


class PlaylistInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: str = "current"
    next_page: bool = False


class CurrentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: str = "current"


class BaseYouTubeTool(Tool):
    def __init__(self, service, state):
        self.service, self.state = service, state

    def fail(self, error):
        return ToolExecutionResult(False, {"status": error.code}, error=str(error))

    def current(self, channel):
        if channel != "current" or not self.state.current():
            raise YouTubeError("missing_context", "Which channel do you mean? Open the channel first.")
        self.state.touch()


class LatestTool(BaseYouTubeTool):
    name = "youtube_channel_latest_video"
    description = "Get metadata for the current channel's latest upload, including Shorts. Use for latest video details, not its content or transcript."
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
    description = "List the current channel's playlists in numbered pages of ten. Set next_page=true when asked for more playlists. Do not use to play a playlist or search the web."
    input_model = PlaylistInput

    def execute(self, arguments):
        try:
            self.current(arguments.channel)
            if not arguments.next_page:
                self.state.playlist_buffer.clear()
                self.state.playlist_next_token = None
                self.state.last_playlists.clear()
                items, token = self.service.playlists(self.state.current_channel_id)
                self.state.playlist_buffer = [(item["id"], item["title"], item["video_count"]) for item in items]
                self.state.playlist_next_token = token
            elif not self.state.playlist_buffer and self.state.playlist_next_token:
                self.state.last_playlists.clear()
                items, token = self.service.playlists(self.state.current_channel_id, self.state.playlist_next_token)
                self.state.playlist_buffer = [(item["id"], item["title"], item["video_count"]) for item in items]
                self.state.playlist_next_token = token
            shown = self.state.playlist_buffer[:10]
            del self.state.playlist_buffer[:10]
            self.state.last_playlists = [(identifier, title) for identifier, title, count in shown]
            remaining = len(self.state.playlist_buffer)
            more = bool(remaining or self.state.playlist_next_token)
            message = (f"At least {remaining} more available." if self.state.playlist_next_token else f"{remaining} more available.") if more else ("No more playlists." if arguments.next_page else ("Playlists listed." if shown else "This channel has no playlists."))
            return ToolExecutionResult(True, {"playlists": [{"number": i, "id": identifier, "title": title, "video_count": count} for i, (identifier, title, count) in enumerate(shown, 1)], "message": message, "has_more": more})
        except YouTubeError as error:
            return self.fail(error)

class PlayInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["video", "playlist"]
    ref: str = Field(min_length=1, max_length=128)
    destination: Literal["app", "brave"] | None = None


def _open(url, destination, *, video=False):
    from app.youtube.launcher import launch
    chosen = destination or "app"
    try:
        launch(url, chosen)
    except OSError as error:
        return ToolExecutionResult(False, error=f"Could not open requested destination: {error}")
    label = "YouTube app window" if chosen == "app" else "Brave"
    message = f"Opened in {label}" + ("; playback should start automatically." if video else ".")
    return ToolExecutionResult(True, {"message": message})


class OpenChannelTool(BaseYouTubeTool):
    name = "youtube_open_channel"
    description = "Open a YouTube channel: provide exactly one of handle_or_name, channel_id, or candidate_ref. After an ambiguous channel result, ask which candidate and call youtube_open_channel again with candidate_ref (e.g. 1 or second one), never youtube_play. target is app or brave; omit for the default. Do not use web search."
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
            result = _open(channel_url(channel["channel_id"]), arguments.target)
            if result.success:
                self.state.set_channel(channel["channel_id"], channel["title"], channel["uploads"])
                result.data.update({"channel_id": channel["channel_id"], "title": channel["title"]})
            return result
        except YouTubeError as error:
            return self.fail(error)


class PlayTool(BaseYouTubeTool):
    name = "youtube_play"
    description = "Open a YouTube video or playlist by validated ID, latest video, or a one-based position from the last listing. Use playlist for 'that playlist'; ask if ambiguous. Do not promise playback control."
    input_model = PlayInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments):
        from app.youtube.launcher import video_url
        from app.youtube_identity import VIDEO_ID
        from app.youtube.service import PLAYLIST
        ref = arguments.ref.strip().lower()
        ordinals = {"first": "1", "first one": "1", "second": "2", "second one": "2", "third": "3", "third one": "3"}
        ref = ordinals.get(ref.removeprefix("the "), ref)
        values = self.state.last_videos if arguments.target == "video" else self.state.last_playlists
        if ref == "latest" and arguments.target != "video":
            return ToolExecutionResult(False, error="Which playlist do you mean? Specify a number or ID.")
        if ref in {"latest", "that", "that playlist", "that video"} or ref.isdigit():
            if not self.state.current():
                return ToolExecutionResult(False, error="Which channel and item do you mean? The YouTube context is missing or stale.")
            index = int(ref) - 1 if ref.isdigit() else 0
            if index < 0 or index >= len(values) or (ref.startswith("that") and len(values) != 1):
                return ToolExecutionResult(False, error="Which video or playlist do you mean? Please specify an item.")
            identifier = values[index][0]
            self.state.touch()
        else:
            identifier = arguments.ref
        try:
            if arguments.target == "video":
                if not VIDEO_ID.fullmatch(identifier):
                    raise ValueError("Invalid video ID")
                url = video_url(identifier)
            else:
                if not PLAYLIST.fullmatch(identifier):
                    raise ValueError("Invalid playlist ID")
                first = self.service.first_video(identifier)
                url = video_url(first, identifier)
            return _open(url, arguments.destination, video=True)
        except (YouTubeError, ValueError) as error:
            return ToolExecutionResult(False, error=str(error))
