"""Contract for direct YouTube dispatch, independent of YouTube or a live model."""

import json

import pytest
from pydantic import BaseModel, ConfigDict

from app.fake_provider import FakeLLMProvider
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.session import ConversationState
from app.tools import Tool, ToolExecutionResult, ToolRegistry


VIDEO = "abcdefghijk"
CHANNEL = "UC" + "a" * 22
URL = f"https://www.youtube.com/watch?v={VIDEO}"
MODEL_REPLY = "The model handled this request."
DIRECT_REPLY = "The direct tool handled this request."
VERIFIED_LINE = "Playback observed for matching title: NASA update."

# An empty tool sequence means defer the whole request to the model.
CASES = [
    pytest.param("play NASA's latest video", ("youtube_open_channel", "youtube_channel_latest_video", "youtube_play"), id="latest-accept-channel"),
    pytest.param("play their latest video", ("youtube_channel_latest_video", "youtube_play"), id="latest-accept-current"),
    pytest.param("play the latest video from NASA, then pause it", (), id="latest-reject-extra-clause"),
    pytest.param("play their latest video after a few seconds", (), id="latest-reject-delay"),
    pytest.param("play it", ("youtube_play",), id="play-accept-pronoun"),
    pytest.param("play the first one", ("youtube_play",), id="play-accept-ordinal"),
    pytest.param("play 1", ("youtube_play",), id="play-accept-number"),
    pytest.param(URL, ("youtube_play",), id="play-accept-pasted-url"),
    pytest.param(f"play {URL}", ("youtube_play",), id="play-accept-url"),
    pytest.param(f"play {VIDEO}", ("youtube_play",), id="play-accept-id"),
    pytest.param("play Known NASA Video", ("youtube_play",), id="play-accept-exact-reference"),
    pytest.param("play the 2031 Lex Fridman episode with Linus", (), id="play-reject-free-form-title"),
    pytest.param("play Known NASA Video, then pause it", (), id="play-reject-extra-clause"),
    pytest.param(f"play {URL}, then pause it", (), id="play-reject-url-with-extra-clause"),
    pytest.param("i play gta 6", (), id="play-reject-statement"),
    pytest.param("pause", ("youtube_pause",), id="pause-accept-bare"),
    pytest.param("pause it", ("youtube_pause",), id="pause-accept-pronoun"),
    pytest.param("pause it after a few seconds", (), id="pause-reject-delay"),
    pytest.param("resume", ("youtube_resume",), id="resume-accept-bare"),
    pytest.param("resume it, then tell me about NASA", (), id="resume-reject-extra-clause"),
    pytest.param("skip forward 30 seconds", ("youtube_seek",), id="seek-accept-relative"),
    pytest.param("skip forward 30 seconds, then pause it", (), id="seek-reject-extra-clause"),
    pytest.param("what's playing", ("youtube_status",), id="status-accept"),
    pytest.param("How many views does it have?", ("youtube_video_details",), id="details-accept-pronoun"),
    pytest.param("How many views does it have? Then pause it.", (), id="details-reject-extra-clause"),
    pytest.param("my life felt like it paused for a second", (), id="details-reject-statement"),
    pytest.param("What do people think of it?", ("youtube_perception",), id="perception-accept-pronoun"),
    pytest.param("What do people think of it? Then pause it.", (), id="perception-reject-extra-clause"),
    pytest.param("i like it", (), id="rating-reject-statement"),
    pytest.param("it feels like a long day", (), id="details-reject-feeling"),
    pytest.param("why did it pause", (), id="pause-reject-question"),
    pytest.param("don't pause it", (), id="pause-reject-negative"),
    pytest.param("please pause it", ("youtube_pause",), id="pause-either-please"),
    pytest.param("can you pause it", ("youtube_pause",), id="pause-either-polite"),
    pytest.param("pause the video", ("youtube_pause",), id="pause-either-video"),
    pytest.param("pause it please", ("youtube_pause",), id="pause-either-suffix"),
    pytest.param("play the latest video from NASA", ("youtube_open_channel", "youtube_channel_latest_video", "youtube_play"), id="latest-either-from"),
    pytest.param("go back 10 seconds", ("youtube_seek",), id="seek-either-back"),
    pytest.param("Pause it.", ("youtube_pause",), id="pause-accept-punctuation"),
    pytest.param("PAUSE", ("youtube_pause",), id="pause-accept-uppercase"),
    pytest.param("play it!", ("youtube_play",), id="play-accept-punctuation"),
]

EITHER = {URL, "skip forward 30 seconds", "what's playing", "please pause it", "can you pause it",
          "pause the video", "pause it please", "play the latest video from NASA", "go back 10 seconds"}


class Arguments(BaseModel):
    model_config = ConfigDict(extra="allow")


class RecordingTool(Tool):
    input_model = Arguments
    description = "Record a direct YouTube tool call."

    def __init__(self, name, calls, data=None):
        self.name = name
        self.calls = calls
        self.data = data if data is not None else {"message": DIRECT_REPLY}

    def execute(self, arguments):
        self.calls.append(self.name)
        return ToolExecutionResult(True, self.data)


@pytest.mark.parametrize("prompt, expected_calls, focused", [
    pytest.param(*case.values, focused, id=f"{case.id}-{'focus' if focused else 'no-focus'}")
    for case in CASES for focused in ((True,) if case.values[1] else (True, False))
])
def test_direct_youtube_matcher_consumes_the_whole_request(prompt, expected_calls, focused):
    calls = []
    names = sorted({name for case in CASES for name in case.values[1]})
    registry = ToolRegistry([RecordingTool(name, calls) for name in names])
    state = ConversationState()
    state.youtube.set_channel(CHANNEL, "NASA", "PLuploads")
    state.youtube.last_videos = [(VIDEO, "Known NASA Video")]
    if focused:
        state.youtube.references.set_focus("youtube_video", VIDEO, "Known NASA Video", {})
    responses = [LLMResponse(text=MODEL_REPLY)]
    if prompt in EITHER:
        name = "youtube_play" if prompt.startswith("play the latest") else expected_calls[0]
        args = {"youtube_play": {"kind": "video", "ref": "latest" if prompt.startswith("play the latest") else URL},
                "youtube_seek": {"relative_seconds": -10 if prompt.startswith("go back") else 30}}
        responses = [LLMResponse(tool_call=ToolCall(name, args.get(name, {}))),
                     LLMResponse(text='{"remaining": ""}')]
    provider = FakeLLMProvider(responses)

    reply = Orchestrator(provider, registry, state=state).process(prompt)

    if prompt == "play the latest video from NASA" and provider.calls:
        assert calls == ["youtube_play"]
    else:
        assert calls == list(expected_calls)
    if expected_calls:
        assert DIRECT_REPLY in reply
        if prompt not in EITHER:
            assert not provider.calls
    else:
        assert reply == MODEL_REPLY
        assert len(provider.calls) == 1


@pytest.mark.parametrize("prompt", ["pause it", "play it"])
def test_empty_context_does_not_search_or_ask_model_to_guess(prompt):
    calls = []
    registry = ToolRegistry([RecordingTool(name, calls) for name in
                             ("youtube_play", "youtube_pause", "youtube_search")])
    provider = FakeLLMProvider([LLMResponse(text=MODEL_REPLY)])
    reply = Orchestrator(provider, registry, state=ConversationState()).process(prompt)
    assert "nothing" in reply.casefold() or "no video" in reply.casefold()
    assert not calls and not provider.calls


@pytest.mark.parametrize("request_text, remainder, followup, suffix", [
    ("open NASA's channel and play the latest video", '{"remaining": ""}', None, ""),
    ("play the latest video from NASA, then pause it", '{"remaining": "pause it"}',
     LLMResponse(tool_call=ToolCall("youtube_pause", {})), ""),
    ("play the latest video from NASA, pause it after a few seconds",
     '{"remaining": "pause it after a few seconds"}', LLMResponse(tool_call=ToolCall("youtube_pause", {})),
     "\nI can't time a pause, but I can pause it now if you ask."),
    ("open NASA's channel and play the latest video", "invalid JSON", None,
     "\nI couldn't check the rest of the request."),
    ("open NASA's channel and play the latest video", None, None,
     "\nI couldn't check the rest of the request."),
])
def test_model_selected_latest_checks_remainder_once(request_text, remainder, followup, suffix):
    calls = []
    registry = ToolRegistry([
        RecordingTool("youtube_open_channel", calls),
        RecordingTool("youtube_channel_latest_video", calls),
        RecordingTool("youtube_play", calls, {"message": VERIFIED_LINE, "title": "NASA update"}),
        RecordingTool("youtube_pause", calls, {"status": "confirmed", "message": "Paused."}),
    ])
    responses = [LLMResponse(tool_call=ToolCall("youtube_open_channel", {"handle_or_name": "NASA"}))]
    if remainder is not None:
        responses.append(LLMResponse(text=remainder))
    if followup:
        responses.append(followup)
    provider = FakeLLMProvider(responses)
    state = ConversationState()
    state.youtube.set_channel(CHANNEL, "NASA", "PLuploads")

    reply = Orchestrator(provider, registry, state=state).process(request_text)

    assert reply == VERIFIED_LINE + suffix
    assert calls == ["youtube_open_channel", "youtube_channel_latest_video", "youtube_play"] + (
        ["youtube_pause"] if followup and not suffix else []
    )
    assert len(provider.calls) == (3 if followup else 2)
    check = provider.calls[1]
    assert check.tools == [] and check.conversation is None and check.tool_call is None
    assert json.loads(check.prompt) == {"request": request_text, "result": VERIFIED_LINE}
    if followup:
        assert provider.calls[2].tools
        assert provider.calls[2].prompt == request_text
        assert provider.calls[2].tool_result["message"] == VERIFIED_LINE


def test_model_cannot_pause_a_standalone_delayed_request():
    calls = []
    registry = ToolRegistry([RecordingTool("youtube_pause", calls)])
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall("youtube_pause", {}))])

    reply = Orchestrator(provider, registry).process("pause it after a few seconds")

    assert reply == "I can't time a pause, but I can pause it now if you ask."
    assert not calls and len(provider.calls) == 1


def test_play_logs_route_and_reference_without_unredacting_audit(caplog):
    registry = ToolRegistry([RecordingTool("youtube_play", [])])
    provider = FakeLLMProvider([])
    url = URL + "&key=must-not-appear"

    with caplog.at_level("INFO"):
        Orchestrator(provider, registry).process(f"play {url}")

    assert "handled_by=direct:play" in caplog.text
    assert 'ref=' not in caplog.text and URL not in caplog.text
    assert "must-not-appear" not in caplog.text
    assert registry.audit_logger.records[-1]["arguments"] == "[REDACTED]"
