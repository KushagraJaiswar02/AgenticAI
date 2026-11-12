"""Small verified-reference store; records are never authorization grants."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
import re
import unicodedata


def normalize_video_name(value):
    value = unicodedata.normalize('NFKC', value).casefold()
    return ' '.join(re.findall(r'\w+', value))


ACTION_TYPES = {
    'pause': {'youtube_video'}, 'resume': {'youtube_video'}, 'seek': {'youtube_video'},
    'like': {'youtube_video'}, 'dislike': {'youtube_video'}, 'comment': {'youtube_video'},
    'details': {'youtube_video'}, 'read_file': {'file'},
}


@dataclass(frozen=True)
class Reference:
    kind: str
    id: str
    title: str
    bound_at: datetime
    data: dict[str, Any] = field(default_factory=dict)


class ReferenceStore:
    def __init__(self):
        self.slots: dict[str, list[Reference]] = {}
        self.focus: dict[str, Reference] = {}
        self.recent_videos: list[Reference] = []
        self.video_search_cache: dict[str, str] = {}

    def set_focus(self, kind: str, identifier: str, title: str, data: dict):
        if not identifier or not title:
            raise ValueError('A focus requires an identity and title')
        ref = Reference(kind, identifier, title, datetime.now(timezone.utc), dict(data))
        self.focus[kind] = ref
        if kind == 'youtube_video':
            verified = self.slots.get(kind, [])
            if verified and verified[0].id != identifier:
                self.clear(kind)
            self.recent_videos = [ref] + [item for item in self.recent_videos if item.id != identifier][:4]
        return ref

    def find_recent_videos(self, query: str):
        name = normalize_video_name(query)
        tokens = [x for x in name.split() if x not in {'the', 'a', 'an', 'song', 'video', 'official', 'music'}]
        if not tokens:
            return []
        return [ref for ref in self.recent_videos
                if all(token in normalize_video_name(ref.title + ' ' + str(ref.data.get('channel_name') or ''))
                       for token in tokens)]

    def clear(self, kind: str):
        self.slots.pop(kind, None)

    def bind_collection(self, kind: str, items: list[dict]):
        """Record observed search results; these are not playback or write grants."""
        now = datetime.now(timezone.utc)
        self.slots[kind] = [Reference(kind, item['id'], item.get('title') or 'Untitled', now, dict(item)) for item in items]

    def bind(self, kind: str, identifier: str, title: str, data: dict, *, verified: bool):
        if not verified or not identifier or not title:
            raise ValueError('A reference requires a verified identity and title')
        data = dict(data)
        if kind == 'youtube_video':
            # A binding alone never authorizes a write; verify live immediately before it.
            data['write_ok'] = False
        ref = Reference(kind, identifier, title, datetime.now(timezone.utc), data)
        self.slots[kind] = [ref]
        if kind == 'youtube_video':
            self.set_focus(kind, identifier, title, data)
        return ref

    def resolve(self, action: str, pronoun: str, still_valid: Callable[[Reference], tuple[bool, str | None]]):
        del pronoun
        candidates = [ref for kind in ACTION_TYPES.get(action, set()) for ref in self.slots.get(kind, [])]
        if len(candidates) != 1:
            return None, 'ambiguous' if candidates else 'missing', None
        ref = candidates[0]
        valid, current_title = still_valid(ref)
        return (ref, 'verified', None) if valid else (None, 'changed' if current_title else 'unavailable', current_title)
