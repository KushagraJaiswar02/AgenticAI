"""Policy-registered YouTube media status and reversible controls."""
import asyncio
import math
from typing import Literal
from dataclasses import asdict
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.media_session import configured_app_id, normalize_title, normalize_channel, estimate_position, _manager, _snapshot, eligible_youtube_app_ids
from app.policy import RiskLevel
from app.tools import Tool, ToolExecutionResult


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["auto", "app", "brave"] = Field(default="auto", description="Use app or brave only when the user explicitly chooses that target; otherwise use auto.")
    reference: bool = Field(default=False, description="Resolve an explicit reference to the previously verified video.")


class SeekInput(Empty):
    relative_seconds: float | None = Field(default=None, ge=-86400, le=86400, allow_inf_nan=False)
    absolute_seconds: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)

    @model_validator(mode="after")
    def one_position(self):
        if (self.relative_seconds is None) == (self.absolute_seconds is None):
            raise ValueError("Provide exactly one relative or absolute position")
        return self


def _label(snapshot, app_id):
    return "Brave" if snapshot.app_id == 'Brave' else "app"


def _candidates(pairs, app_id, target="auto"):
    allowed = eligible_youtube_app_ids(app_id)
    candidates = [(s, x) for s, x in pairs if x.app_id in allowed]
    if target != "auto":
        candidates = [(s, x) for s, x in candidates if (x.app_id != 'Brave') == (target == 'app')]
    return candidates


def select_session(pairs, state, app_id, destination=None):
    """Compatibility helper for selecting a playing session."""
    candidates = _candidates(pairs, app_id, destination or "auto")
    if not candidates:
        return None, "No eligible YouTube media session found"
    playing = [p for p in candidates if p[1].playback_status == 4]
    if len(playing) > 1 or (not playing and len(candidates) > 1):
        return None, "Multiple YouTube sessions are available; specify which session to use"
    return (playing[0] if playing else candidates[0]), None


def _selection(pairs, app_id, action, target):
    all_candidates = _candidates(pairs, app_id)
    if not all_candidates:
        return None, {"status": "session_not_found", "message": "No YouTube app or Brave media session found."}
    candidates = _candidates(pairs, app_id, target)
    fits = [p for p in candidates if action not in {"pause", "resume"} or
            p[1].playback_status == (5 if action == "resume" else 4)]
    if len(fits) > 1:
        options = [{"app": _label(x, app_id), "title": x.title, "state": x.status} for _, x in fits]
        return None, {"status": "needs_choice", "candidates": options,
                      "message": "Which session do you mean: " + "; ".join(f"{x['app']}: '{x['title']}'" for x in options) + "?"}
    if not fits:
        descriptions = [f"{_label(x, app_id)} is playing '{x.title}'" if x.playback_status == 4
                        else f"{_label(x, app_id)} is {x.status.lower()} ('{x.title}')" for _, x in all_candidates]
        return None, {"status": "no_matching_state", "message": ". ".join(descriptions) + "."}
    return fits[0], None


class MetadataUnavailable(Exception):
    pass


class MediaController:
    def __init__(self, state, api, manager_factory=_manager, snapshot=_snapshot, delay=0.5):
        self.state, self.api = state, api
        self.manager_factory, self.snapshot, self.delay = manager_factory, snapshot, delay

    def run(self, action, args=None):
        try:
            return asyncio.run(self._run(action, args))
        except Exception:
            return {"status": "unavailable", "reason": "Media session unavailable"}

    async def _run(self, action, args):
        manager = await self.manager_factory()
        pairs = [(s, await self.snapshot(s)) for s in manager.get_sessions()]
        app_id = configured_app_id()
        if getattr(args, 'reference', False) or (action in {'pause', 'resume', 'seek'} and self.state.references.focus.get('youtube_video')):
            def validate(ref):
                app_sessions = [(s, snap) for s, snap in pairs if snap.app_id in eligible_youtube_app_ids(app_id)]
                expected_channel = normalize_channel(ref.data.get('channel_name'))
                matches = [snap for _, snap in app_sessions if normalize_title(snap.title) == normalize_title(ref.title)
                           and (not normalize_channel(snap.artist) or not expected_channel or normalize_channel(snap.artist) == expected_channel)]
                if matches:
                    return True, None
                if len(app_sessions) == 1:
                    snap = app_sessions[0][1]
                    return False, f"{snap.title} ({snap.artist})" if snap.artist else snap.title
                return False, None
            focus = self.state.references.focus.get('youtube_video')
            verified_refs = self.state.references.slots.get('youtube_video', [])
            if action in {'pause', 'resume', 'seek'} and focus and not verified_refs:
                valid, current = validate(focus)
                if not valid:
                    return {'status': 'unavailable', 'message': "I couldn't confirm that video is playing."}
                ref, status = focus, 'verified'
            else:
                ref, status, current = self.state.references.resolve(action, 'it', validate)
            if ref is None:
                if status == 'changed':
                    previous_ref = self.state.references.slots['youtube_video'][0]
                    previous = previous_ref.title
                    if previous_ref.data.get('channel_name'):
                        previous += f" ({previous_ref.data['channel_name']})"
                    return {'status': 'needs_choice', 'message': f"That's now '{current}', not '{previous}'. Do you mean this one?"}
                return {'status': 'needs_choice', 'message': 'Which video do you mean? I cannot verify the previously opened video.'}
            expected_channel = normalize_channel(ref.data.get('channel_name'))
            pairs = [(s, snap) for s, snap in pairs if snap.app_id in eligible_youtube_app_ids(app_id)
                     and normalize_title(snap.title) == normalize_title(ref.title)
                     and (not normalize_channel(snap.artist) or not expected_channel or normalize_channel(snap.artist) == expected_channel)]
        selected, problem = _selection(pairs, app_id, action, getattr(args, "target", "auto"))
        if selected is None:
            if problem.get("status") == "needs_choice":
                self.state.media_choice_turn = self.state.turn
                self.state.media_choice_message = problem["message"]
            return problem
        if getattr(self.state, "media_choice_turn", None) == self.state.turn:
            return {"status": "needs_choice", "message": self.state.media_choice_message}
        session, before = selected
        expected = getattr(self.state, "clarification_expected_title", None)
        if expected and normalize_title(expected) != normalize_title(before.title):
            return {"status": "unavailable", "message": "The selected session changed; please request the action again."}
        chosen = "brave" if before.app_id == 'Brave' else "app"
        label = _label(before, app_id)
        position = estimate_position(before)
        if action == "status":
            data = asdict(before)
            if data["last_updated_time"] is not None:
                data["last_updated_time"] = data["last_updated_time"].isoformat()
            data.update(position)
            data["status"] = before.status
            data["channel"] = before.artist or None
            return {"status": "ok", "target": chosen, "message": f"{label}: '{before.title}' is {before.status.lower()}.", "session": data}
        if action == "details":
            try:
                metadata = self.metadata(before)
            except MetadataUnavailable as exc:
                return {"status": "unavailable", "target": chosen, "message": f"YouTube video details are unavailable: {exc}"}
            if not metadata or not metadata.get("data"):
                return {"status": "not_found", "target": chosen, "message": f"No matching video details found for '{before.title}' in {label}."}
            field_map = {"views": "view_count", "likes": "like_count", "description": "description", "upload_date": "published_at", "duration": "duration"}
            requested = args.fields or list(field_map)
            return {"status": "ok", "target": chosen, "title": before.title, "app": label, "provenance": metadata["provenance"], "details": {key: metadata["data"].get(field_map[key]) for key in requested}}
        enabled = {"pause": before.pause_enabled, "resume": before.play_enabled, "seek": before.seek_enabled}[action]
        if not enabled:
            return {"status": "unavailable", "target": chosen, "reason": f"{action} is disabled for '{before.title}' in {label}"}
        target = None
        if action == "seek":
            if before.duration_s is None or before.duration_s <= 0 or position["position_s"] is None:
                return {"status": "unavailable", "target": chosen, "reason": "Seek requires a known duration and position"}
            requested = args.absolute_seconds if args.absolute_seconds is not None else position["position_s"] + args.relative_seconds
            target = max(0, min(before.duration_s, requested))
            accepted = bool(await session.try_change_playback_position_async(int(target * 10_000_000)))
        elif action == "pause":
            accepted = bool(await session.try_pause_async())
        else:
            accepted = bool(await session.try_play_async())
        if not accepted:
            return {"status": "rejected", "target": chosen, "message": f"{action.capitalize()} was rejected for '{before.title}' in {label}.", "request_accepted": False, "effect_observed": False}
        await asyncio.sleep(self.delay)
        try:
            new_pairs = [(s, await self.snapshot(s)) for s in manager.get_sessions()]
            matching = [x for _, x in new_pairs if x.app_id == before.app_id and normalize_title(x.title) == normalize_title(before.title)]
        except Exception:
            matching = []
        observed = False
        if len(matching) == 1:
            after = matching[0]
            if action == "pause": observed = after.playback_status == 5
            elif action == "resume": observed = after.playback_status == 4
            else:
                measured = estimate_position(after)["position_s"]
                observed = measured is not None and abs(measured - target) <= (3 if after.playback_status == 4 else 2)
        verb = {"pause": "Paused", "resume": "Resumed", "seek": "Sought"}[action]
        message = (f"{verb} '{before.title}' in {label}." if observed else
                   f"{action.capitalize()} requested for '{before.title}' in {label}, not confirmed.")
        return {"status": "confirmed" if observed else "requested, not confirmed", "target": chosen,
                "message": message, "request_accepted": True, "effect_observed": observed, "target_s": target}

    def _search_once(self, query):
        from app.youtube_api import YouTubeAPI, _RequestBudget, _SearchPage, _active_budget, _snippet
        if not isinstance(self.api, YouTubeAPI):
            return self.api.search(query, limit=10)["videos"]
        budget = _active_budget.get() or _RequestBudget()
        with self.api._client() as client:
            page = self.api._get(client, "search", {"part": "snippet", "type": "video", "q": query, "maxResults": 10}, _SearchPage, budget)
        return [{"video_id": item.id.videoId, **_snippet(item.snippet)} for item in page.items]

    def metadata(self, snap):
        key = (normalize_title(snap.title), normalize_title(snap.artist))
        known = (self.state.playback_video_id and self.state.playback_destination == "brave"
                 and snap.app_id == "Brave" and key[0] and normalize_title(self.state.playback_title) == key[0])
        if not all(key) and not known:
            return None
        if known and not key[1]:
            key = (key[0], "video:" + self.state.playback_video_id)
        if key in self.state.metadata_cache:
            return self.state.metadata_cache[key]
        try:
            if known:
                identifier = self.state.playback_video_id
                label = "launched video ID; title matched"
            else:
                found = self._search_once((snap.title + " " + snap.artist)[:300])
                matches = [x for x in found if normalize_title(x.get("title")) == key[0]
                           and normalize_title(x.get("channel_name")) == key[1]]
                if len(matches) != 1:
                    self.state.metadata_cache[key] = None
                    return None
                identifier = matches[0]["video_id"]
                label = "matched by title and channel, unconfirmed"
            item = self.api.metadata([identifier]).get(identifier)
            result = {"provenance": label, "data": item} if item else None
            self.state.metadata_cache[key] = result
            return result
        except Exception as exc:
            from app.youtube_api import YouTubeError
            reason = str(exc) if isinstance(exc, YouTubeError) else "API connection or response failed"
            raise MetadataUnavailable(reason) from exc


class DetailsInput(Empty):
    fields: list[Literal["views", "likes", "description", "upload_date", "duration"]] = Field(default_factory=list, max_length=5)
    video: str | None = Field(default=None, max_length=2048)


class MediaTool(Tool):
    input_model = Empty
    risk_level = RiskLevel.LOW
    action = ""
    def __init__(self, controller): self.controller = controller
    def execute(self, arguments):
        data = self.controller.run(self.action, arguments)
        if data.get("target") in {"app", "brave"}:
            from app.audit import AuditLogger
            AuditLogger().record(tool_name=self.name, chosen_target=data["target"], execution_result=data.get("status"))
        return ToolExecutionResult(True, data)


class StatusTool(MediaTool):
    name = "youtube_status"
    description = "Read YouTube media session status and position without fetching video details. Set target app or brave only when the user explicitly chose it; otherwise use auto."
    action = "status"
    def execute(self, arguments):
        focus = self.controller.state.references.focus.get('youtube_video')
        if arguments.reference and focus:
            return ToolExecutionResult(True, {'message': f"Focused video: {focus.title}"})
        return super().execute(arguments)
class PauseTool(MediaTool):
    name = "youtube_pause"
    description = "Pause a YouTube session. Set target app or brave only when the user explicitly chose it; otherwise use auto and ask when multiple sessions match."
    action = "pause"
class ResumeTool(MediaTool):
    name = "youtube_resume"
    description = "Resume a YouTube session. Set target app or brave only when the user explicitly chose it; otherwise use auto and ask when multiple sessions match."
    action = "resume"
class SeekTool(MediaTool):
    name = "youtube_seek"
    description = "Seek a YouTube session using relative or absolute seconds. Set target app or brave only when the user explicitly chose it; otherwise use auto and ask when multiple sessions match."
    input_model = SeekInput
    action = "seek"


class DetailsTool(MediaTool):
    name = "youtube_video_details"
    description = "Use for any question about the playing video's views, likes, description, upload date or duration. Use YouTube API; never open a browser or web search for these details. Set target app or brave only when the user explicitly chose it; otherwise use auto and ask when multiple sessions match."
    input_model = DetailsInput
    risk_level = RiskLevel.SAFE
    action = "details"
    def execute(self, arguments):
        from app.youtube_identity import video_id
        focus = self.controller.state.references.focus.get('youtube_video')
        if arguments.video or (arguments.reference and focus):
            try:
                identifier = video_id(arguments.video) if arguments.video else focus.id
                metadata = self.controller.api.metadata([identifier]).get(identifier)
                if not metadata:
                    return ToolExecutionResult(False, error='The YouTube video was not found.')
                self.controller.state.references.set_focus('youtube_video', identifier,
                    metadata.get('title') or (focus.title if focus and focus.id == identifier else identifier), metadata)
                field_map = {'views': 'view_count', 'likes': 'like_count', 'description': 'description',
                             'upload_date': 'published_at', 'duration': 'duration'}
                fields = arguments.fields or list(field_map)
                return ToolExecutionResult(True, {'title': metadata.get('title') or identifier,
                    'details': {key: metadata.get(field_map[key]) for key in fields}, 'provenance': 'YouTube API'})
            except Exception as exc:
                from app.youtube_api import YouTubeError
                return ToolExecutionResult(False, error=str(exc) if isinstance(exc, (ValueError, YouTubeError)) else 'YouTube video details are unavailable.')
        return super().execute(arguments)


def create_media_tools(state, api):
    controller = MediaController(state, api)
    return [StatusTool(controller), PauseTool(controller), ResumeTool(controller), SeekTool(controller), DetailsTool(controller)]
