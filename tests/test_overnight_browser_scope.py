import pytest

from app.fake_provider import FakeLLMProvider
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.tools import ToolRegistry
from tests.test_youtube_direct_matchers import RecordingTool


@pytest.mark.parametrize("name, args, label, host", [
    ("open_url", {"url": "https://elsewhere.example/private-path?private-query=123"}, "navigation", "elsewhere.example"),
    ("search_web", {"query": "private-query"}, "a web search", None),
])
def test_research_denial_reports_action_without_destination(name, args, label, host, caplog):
    calls = []
    url = "https://guide.example/index"
    registry = ToolRegistry([
        RecordingTool("open_url", calls, {"url": url}),
        RecordingTool("search_web", calls),
        RecordingTool("get_page_content", calls, {
            "url": url, "status": "available", "content": "Some index text",
            "links": [{"url": "https://guide.example/topic", "text": "Topic"}],
            "matches": [], "unmatched_topics": ["topic"],
        }),
    ])
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("open_url", {"url": url})),
        LLMResponse(tool_call=ToolCall("get_page_content", {"topics": ["topic"], "continue_research": True})),
        LLMResponse(tool_call=ToolCall(name, args)),
    ])
    with caplog.at_level("INFO"):
        reply = Orchestrator(provider, registry).process(f"Explain topic at {url}")
    assert reply == f"I blocked {label} because it was outside the browser research scope."
    assert calls == ["open_url", "get_page_content"]
    assert registry.audit_logger.records[-1]["action"] == name
    assert "target_host" not in registry.audit_logger.records[-1]
    assert host is None or host not in caplog.text
    assert "private-path" not in caplog.text and "private-query" not in caplog.text
