from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import BaseModel, ConfigDict

from app.entity_registration import active_conversation, register_outcome
from app.entity_context import EntityProvenance, EntityReference
from app.filesystem_context import FilesystemContext
from app.filesystem_security import FilesystemBoundary, FilesystemBoundaryError
from app.filesystem_tools import create_filesystem_tools
from app.policy import PolicyDeniedError, RiskLevel
from app.session import ConversationState
from app.tools import Tool, ToolRegistry, ToolExecutionResult
from app.youtube.tools import LatestTool
from app.youtube.state import YouTubeState

NOW = datetime(2026, 11, 9, tzinfo=timezone.utc)
VIDEO = "abcdefghijk"
CHANNEL = "UC" + "a" * 22

class Clock:
    def __init__(self): self.now = NOW
    def __call__(self): return self.now


def run(state, name, data, *, success=True, status="completed", tool=None, arguments=None):
    return register_outcome(state, name, arguments or {}, ToolExecutionResult(success, data), status, "request-1", state.entities._now(), tool)


def make_state():
    clock = Clock()
    return ConversationState(entity_clock=clock), clock


def test_youtube_search_latest_channel_playlist_and_inspect():
    state, _ = make_state()
    assert run(state, "youtube_search", {"status": "available", "videos": [
        {"video_id": VIDEO, "title": "Video", "channel_id": CHANNEL, "channel_name": "Channel"},
        {"video_id": "bad", "title": "Bad"}]}) == 1
    original = state.entities.by_type("video")[0]
    assert original.attributes["channel_id"] == CHANNEL
    assert run(state, "youtube_channel_latest_video", {"video_id": VIDEO, "title": "Updated", "duration": "PT2M", "likes": 5}) == 1
    updated = state.entities.by_type("video")[0]
    assert updated.entity_id == original.entity_id and updated.label == "Updated"
    assert updated.attributes["likes"] == 5 and updated.provenance.source_tool == "youtube_search"
    assert run(state, "youtube_open_channel", {"channel_id": CHANNEL, "title": "Channel"}) == 1
    assert run(state, "youtube_list_playlists", {"playlists": [{"id": "PL123", "title": "Playlist"}, {"id": "-bad", "title": "bad"}]}) == 1
    assert len(state.entities.by_type("channel")) == len(state.entities.by_type("playlist")) == 1
    evidence = {"status": "available", "evidence": {"video_id": VIDEO, "metadata": {"video_id": VIDEO, "title": "Inspected", "like_count": 8}}}
    assert run(state, "youtube_inspect", evidence) == 1
    assert state.entities.by_type("video")[0].attributes["likes"] == 8


@pytest.mark.parametrize("name,data", [
    ("youtube_search", {"status":"available", "videos":[{"title":"No ID"}]}),
    ("youtube_channel_latest_video", {"status":"failed", "video_id":VIDEO, "title":"Not valid"}),
    ("youtube_open_channel", {"channel_id":CHANNEL, "title":"Multiple", "candidates":[]}),
    ("youtube_video_details", {"status":"ok", "title":"SMTC title", "details":{"views":9}}),
    ("get_page_content", {"status":"available", "content":"https://example.org/"}),
])
def test_unproven_results_do_not_register(name, data):
    state, _ = make_state()
    assert run(state, name, data) == 0
    assert state.entities.recent() == []


def test_failed_status_denied_and_text_only():
    state, _ = make_state()
    data = {"video_id": VIDEO, "title": "Video"}
    assert run(state, "youtube_channel_latest_video", data, success=False) == 0
    assert run(state, "youtube_channel_latest_video", data, status="denied") == 0
    assert run(state, "youtube_channel_latest_video", {**data, "error":"partial failure"}) == 0
    assert run(state, "youtube_channel_latest_video", "Video: abcdefghijk") == 0
    assert not state.entities.recent()


def test_browser_navigation_and_ordered_sources():
    state, _ = make_state()
    assert run(state, "open_url", {"status":"navigated", "url":"https://example.org/page", "title":"Page"}, arguments={"url":"https://example.org/page"}) == 1
    assert run(state, "open_url", {"status":"failed", "url":"https://example.org/bad", "title":"Bad"}) == 0
    assert run(state, "open_url", {"status":"navigated", "http_status":403, "url":"https://example.org/denied", "title":"Denied"}) == 0
    assert run(state, "open_url", {"status":"navigated", "url":"http://127.0.0.1/", "title":"Local"}) == 0
    assert run(state, "open_url", {"status":"navigated", "url":"https://example.org/", "title":"Search"}, arguments={"url":"https://example.org/?q=private"}) == 0
    assert run(state, "search_web", {"status":"navigated", "sources":[{"url":"https://example.org/first", "text":"First"}, {"url":"https://example.org/second", "text":"Second"}]}) == 2
    results = state.entities.by_type("search_result")
    assert {x.label:x.attributes["result_rank"] for x in results} == {"First":1, "Second":2}
    assert len(state.entities.by_type("browser_page")) == 1


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str

class FakeSearch(Tool):
    name = "youtube_search"
    input_model = SearchInput
    def execute(self, arguments):
        return ToolExecutionResult(True, {"status":"available", "videos":[{"video_id":VIDEO, "title":"Video"}]})

class DeniedSearch(FakeSearch):
    risk_level = RiskLevel.FORBIDDEN

class ConfirmationSearch(FakeSearch):
    risk_level = RiskLevel.CONFIRM


def in_context(state, func):
    token = active_conversation.set(state)
    try: return func()
    finally: active_conversation.reset(token)


def test_registry_hook_success_denials_and_no_active_conversation():
    state, _ = make_state()
    registry = ToolRegistry([FakeSearch()])
    assert registry.execute("youtube_search", {"query":"query"}).success
    assert state.entities.recent() == []
    assert in_context(state, lambda: registry.execute("youtube_search", {"query":"query"})).success
    assert state.entities.by_type("video")[0].external_id == VIDEO
    other, _ = make_state()
    with pytest.raises(PolicyDeniedError):
        in_context(other, lambda: ToolRegistry([DeniedSearch()]).execute("youtube_search", {"query":"query"}))
    assert not other.entities.recent()
    from app.policy import ConfirmationRequiredError
    with pytest.raises(ConfirmationRequiredError):
        in_context(other, lambda: ToolRegistry([ConfirmationSearch()]).execute("youtube_search", {"query":"query"}))
    assert not other.entities.recent()


def test_registration_error_does_not_fail_tool(monkeypatch, caplog):
    import app.entity_registration as registration
    state, _ = make_state()
    def fail(*args, **kwargs): raise RuntimeError("secret example")
    monkeypatch.setattr(registration, "register_outcome", fail)
    result = in_context(state, lambda: ToolRegistry([FakeSearch()]).execute("youtube_search", {"query":"query"}))
    assert result.success and "RuntimeError" in caplog.text and "secret example" not in caplog.text


def test_filesystem_success_and_boundary(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    boundary = FilesystemBoundary([root])
    fs = FilesystemContext.create(root, boundary)
    state, _ = make_state()
    tools = ToolRegistry(create_filesystem_tools(boundary, fs))
    assert in_context(state, lambda: tools.execute("create_directory", {"name":"folder"})).success
    assert in_context(state, lambda: tools.execute("create_file", {"name":"a.txt"})).success
    assert in_context(state, lambda: tools.execute("read_file", {"path":"a.txt"})).success
    assert len(state.entities.by_type("folder")) == 1
    file = state.entities.by_type("file")[0]
    assert file.external_id == str(root / "a.txt") and file.provenance.source_tool == "create_file"
    assert len(state.entities.by_type("file")) == 1
    with pytest.raises(FilesystemBoundaryError):
        in_context(state, lambda: tools.execute("read_file", {"path":str(tmp_path / "outside.txt")}))
    assert len(state.entities.recent()) == 2


def test_upsert_fixed_ttl_capacity_and_isolation():
    a, clock = make_state()
    b, _ = make_state()
    assert run(a, "youtube_channel_latest_video", {"video_id":VIDEO, "title":"Initial"}) == 1
    first = a.entities.by_type("video")[0]
    clock.now += timedelta(minutes=50)
    assert run(a, "youtube_channel_latest_video", {"video_id":VIDEO, "title":"Later", "likes":10}) == 1
    later = a.entities.by_type("video")[0]
    assert later.entity_id == first.entity_id and later.expires_at == first.expires_at
    assert later.provenance == first.provenance and not b.entities.recent()
    with pytest.raises(ValueError): b.entities.upsert(later)
    clock.now += timedelta(minutes=10)
    assert a.entities.get(first.entity_id) is None
    a.close()
    assert not b.entities.recent()


def test_capacity_never_evictions_and_success_is_preserved(caplog):
    state = ConversationState(entity_clock=Clock(), entity_max_count=1)
    assert run(state, "youtube_channel_latest_video", {"video_id":VIDEO, "title":"First"}) == 1
    result = in_context(state, lambda: ToolRegistry([FakeSearch()]).execute("youtube_search", {"query":"q"}))
    assert result.success and len(state.entities.recent()) == 1
    assert run(state, "youtube_channel_latest_video", {"video_id":"12345678901", "title":"Second"}) == 0
    assert len(state.entities.recent()) == 1 and "ValueError" in caplog.text


def test_confirmation_rejection_does_not_register():
    state, _ = make_state()
    registry = ToolRegistry([ConfirmationSearch()])
    request = registry.confirmation_manager.create_request("youtube_search", {"query":"query"}, "r1", RiskLevel.CONFIRM)
    with pytest.raises(PolicyDeniedError):
        in_context(state, lambda: registry.execute("youtube_search", {"query":"query"}, request_id="r1", confirmation_request=request, confirmation_response="no"))
    assert not state.entities.recent()


def test_orchestrator_registers_per_conversation_and_clears_context():
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse
    from app.orchestrator import Orchestrator
    a, _ = make_state()
    b, _ = make_state()
    from app.llm import ToolCall
    class FakeLatest(FakeSearch):
        name = "youtube_channel_latest_video"
        def execute(self, arguments):
            return ToolExecutionResult(True, {"video_id": VIDEO, "title": "Video"})
    registry = ToolRegistry([FakeLatest()])
    o = Orchestrator(FakeLLMProvider([LLMResponse(tool_call=ToolCall("youtube_channel_latest_video", {"query":"q"}))]), registry, state=a)
    o.process("find latest video")
    assert a.entities.by_type("video")[0].external_id == VIDEO
    assert not b.entities.recent() and active_conversation.get() is None
    # Outside a conversation turn the same shared registry cannot mutate A.
    registry.execute("youtube_channel_latest_video", {"query":"other"})
    assert len(a.entities.by_type("video")) == 1


def test_actual_browser_navigation_registers_only_success():
    from app.browser_context import BrowserContext
    from app.browser_tools import create_browser_tools
    from tests.test_browser import FakeBrowserBackend
    state, _ = make_state()
    registry = ToolRegistry(create_browser_tools(BrowserContext(_backend=FakeBrowserBackend())))
    assert in_context(state, lambda: registry.execute("open_url", {"url":"https://example.com/page"})).success
    assert state.entities.by_type("browser_page")[0].external_id == "https://example.com/page"
    failed = in_context(state, lambda: registry.execute("open_url", {"url":"http://127.0.0.1/"}))
    assert not failed.success and len(state.entities.by_type("browser_page")) == 1


def test_real_registration_failure_from_invalid_metadata_does_not_modify_existing():
    state, _ = make_state()
    assert run(state, "youtube_channel_latest_video", {"video_id":VIDEO, "title":"Original"}) == 1
    before = state.entities.by_type("video")[0]
    assert run(state, "youtube_channel_latest_video", {"video_id":VIDEO, "title":"x"*257}) == 0
    assert state.entities.by_type("video")[0] == before
