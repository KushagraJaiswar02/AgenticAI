"""Provider-callable YouTube channel tools."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.tools import Tool, ToolExecutionResult
from app.policy import RiskLevel
from app.youtube_api import YouTubeError


class ChannelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handle_or_name: str = Field(min_length=1, max_length=100)
    target: Literal["app", "brave"] | None = None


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
            video = self.service.latest(self.state.uploads_playlist_id)
            self.state.last_videos = [(video["video_id"], video.get("title") or "")]
            return ToolExecutionResult(True, video)
        except YouTubeError as error:
            return self.fail(error)


class PlaylistsTool(BaseYouTubeTool):
    name = "youtube_list_playlists"
    description = "List the current channel's playlists in numbered order. Do not use to play a playlist or search the web."
    input_model = CurrentInput

    def execute(self, arguments):
        try:
            self.current(arguments.channel)
            playlists = self.service.playlists(self.state.current_channel_id)
            self.state.last_playlists = [(p["id"], p["title"]) for p in playlists]
            return ToolExecutionResult(True, {"playlists": [{"number": i, **item} for i, item in enumerate(playlists, 1)], "message": "Playlists listed." if playlists else "This channel has no playlists."})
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
        if destination is not None:
            return ToolExecutionResult(False, error=f"Could not open requested destination: {error}")
        try:
            launch(url, "brave")
        except OSError as fallback_error:
            return ToolExecutionResult(False, error=f"Could not open YouTube app window or Brave: {fallback_error}")
        return ToolExecutionResult(True, {"message": "YouTube app window unavailable; opened in Brave."})
    label = "YouTube app window" if chosen == "app" else "Brave"
    return ToolExecutionResult(True, {"message": f"Opened in {label}." + (" Playback should start automatically." if video else "")})


class OpenChannelTool(BaseYouTubeTool):
    name = "youtube_open_channel"
    description = "Resolve and open a YouTube channel from its @handle or name. Ask the user to choose if the name is ambiguous. Do not use web search."
    input_model = ChannelInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments):
        from app.youtube.launcher import channel_url
        try:
            channel = self.service.resolve(arguments.handle_or_name.strip())
            if "candidates" in channel:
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
        ref = ordinals.get(ref, ref)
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
