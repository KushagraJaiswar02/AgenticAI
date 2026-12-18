"""Session-local YouTube references; never stores credentials or API responses."""
from dataclasses import dataclass, field
from app.reference_store import ReferenceStore


@dataclass
class YouTubeState:
    references: ReferenceStore = field(default_factory=ReferenceStore)
    discovery_topic: str | None = None
    discovery_items: list[dict] = field(default_factory=list)
    current_channel_id: str | None = None
    current_channel_title: str | None = None
    uploads_playlist_id: str | None = None
    last_videos: list[tuple[str, str]] = field(default_factory=list)
    last_playlists: list[tuple[str, str]] = field(default_factory=list)
    last_channel_candidates: list[tuple[str, str, str | None]] = field(default_factory=list)
    candidates_updated_at: int = 0
    playlist_cache: list[tuple[str, str, int | None]] | None = None
    playlist_truncated: bool = False
    playlist_query: str = ""
    playlist_offset: int = 0
    updated_at: int = 0
    turn: int = 0
    playback_destination: str | None = None
    playback_title: str | None = None
    playback_video_id: str | None = None
    metadata_cache: dict = field(default_factory=dict)
    last_read_action: str | None = None
    last_read_arguments: dict = field(default_factory=dict)

    def touch(self):
        self.updated_at = self.turn

    def current(self):
        return bool(self.current_channel_id and self.turn - self.updated_at <= 10)

    def set_channel(self, identifier, title, uploads):
        self.current_channel_id, self.current_channel_title, self.uploads_playlist_id = identifier, title, uploads
        self.references.set_focus('youtube_channel', identifier, title, {'uploads': uploads})
        self.last_channel_candidates.clear()
        self.last_videos.clear()
        self.last_playlists.clear()
        self.playlist_cache = None
        self.playlist_truncated = False
        self.playlist_query = ""
        self.playlist_offset = 0
        self.touch()
