from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
import time
import pytest
from pydantic import BaseModel, ConfigDict
from app.fake_provider import FakeLLMProvider
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.session import ConversationState, PendingClarification, resolve_clarification
from app.tools import Tool, ToolRegistry, ToolExecutionResult, ToolArgumentError
from app.youtube.media_tools import Empty, DetailsInput

CANDIDATES = [{"app":"Brave", "title":"BLUE LOCK Episode 1 English Dub"}, {"app":"app", "title":"Jethalal show"}]

class Media(Tool):
    name = "youtube_pause"
    input_model = Empty
    description = "Pause"
    def __init__(self): self.calls = []
    def execute(self, args):
        self.calls.append(args.target)
        if args.target == "auto":
            return ToolExecutionResult(True, {"status":"needs_choice", "candidates": CANDIDATES, "message":"Which session?"})
        return ToolExecutionResult(True, {"status":"confirmed", "message":f"Paused {args.target}"})

class Details(Media):
    name = "youtube_video_details"
    input_model = DetailsInput
    def execute(self, args):
        self.calls.append((args.target, args.fields))
        if args.target == "auto":
            return ToolExecutionResult(True, {"status":"needs_choice", "candidates":CANDIDATES, "message":"Which video?"})
        return ToolExecutionResult(True, {"status":"ok", "title":"Blue Lock", "details":{"views":42}, "provenance":"unconfirmed"})

def setup():
    pause, details = Media(), Details()
    provider = FakeLLMProvider([LLMResponse(text="new answer")])
    state = ConversationState()
    return Orchestrator(provider, ToolRegistry([pause, details]), state=state), pause, details, provider, state

@pytest.mark.parametrize("answer,target", [("Blue Lock", "brave"), ("Brave", "brave"), ("the app", "app"), ("the second one", "app"), ("Episode one", "brave")])
def test_pause_continues(answer, target):
    orch, pause, _, provider, state = setup()
    assert orch.process("Pause") == "Which session?"
    assert orch.process(answer) == f"Paused {target}"
    assert pause.calls == ["auto", target]
    assert not provider.calls and state.pending_clarification is None


def test_details_continues_without_control():
    orch, pause, details, provider, _ = setup()
    assert orch.process("How many views does it have?") == "Which video?"
    assert "42" in orch.process("Blue Lock episode one")
    assert details.calls == [("auto", ["views"]), ("brave", ["views"])]
    assert pause.calls == [] and provider.calls == []


def test_ambiguous_cancel_and_new_request():
    orch, pause, _, provider, state = setup()
    assert orch.process("pause") == "Which session?"
    assert "Which option" in orch.process("the third one")
    assert state.pending_clarification and pause.calls == ["auto"]
    assert "Cancelled" in orch.process("never mind")
    assert state.pending_clarification is None
    orch.process("pause")
    assert orch.process("instead tell me a joke") == "new answer"
    assert state.pending_clarification is None and pause.calls == ["auto", "auto"]


def test_expiry_and_separate_sessions():
    a, _, _, _, state = setup()
    b, _, _, _, other = setup()
    a.process("pause")
    assert other.pending_clarification is None
    state.pending_clarification.created_at -= 1000
    assert a.process("hello") == "new answer"
    assert state.pending_clarification is None


def test_unrelated_request_after_choice_falls_through():
    orch, pause, _, provider, state = setup()
    assert orch.process('pause') == 'Which session?'
    assert orch.process('tell me a joke') == 'new answer'
    assert state.pending_clarification is None and pause.calls == ['auto']


def test_like_action_is_not_routed_to_like_count():
    orch, _, details, provider, _ = setup()
    assert "can't do that yet" in orch.process('like it')
    assert not details.calls and not provider.calls


def test_ambiguous_match_is_not_guessed():
    cases = [{"id":"app", "label":"Blue Lock one"}, {"id":"brave", "label":"Blue Lock two"}]
    assert resolve_clarification("blue lock", cases) == ("ambiguous", None)


def test_schema_keeps_enum_and_rejects_extra():
    tool = Media()
    schema = ToolRegistry([tool]).definitions()[0].parameters
    assert schema["additionalProperties"] is False
    assert schema["properties"]["target"]["enum"] == ["auto", "app", "brave"]
    with pytest.raises(ToolArgumentError): tool.call({"target":"brave", "unexpected":True})


class SelectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selection: str = ""

class Selection(Tool):
    input_model = SelectionInput
    description = "Select"
    def __init__(self, name, candidates): self.name, self.candidates, self.calls = name, candidates, []
    def execute(self, args):
        self.calls.append(args.selection)
        if not args.selection:
            return ToolExecutionResult(True, {"status":"needs_choice", "missing_slot":"selection", "candidates":self.candidates, "message":"Which result?"})
        return ToolExecutionResult(True, {"message": args.selection})

@pytest.mark.parametrize("name,answer,expected", [("browser_select", "the github one", "https://example.org/GitHub"), ("filesystem_select", "the second one", "C:/files/Second.txt")])
def test_generic_cross_domain_selection(name, answer, expected):
    candidates = [{"id":"https://example.org/GitHub", "label":"GitHub result"}, {"id":"C:/files/Second.txt", "label":"Second file"}]
    tool = Selection(name, candidates)
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall(name, {}))])
    orch = Orchestrator(provider, ToolRegistry([tool]))
    assert orch.process("Select a result") == "Which result?"
    orch.process(answer)
    assert tool.calls == ["", expected]


def test_new_ambiguity_preserves_original():
    tool = Media()
    orch, _, _, _, state = setup()
    orch.process("pause")
    original = state.pending_clarification.original_request
    assert "Which option" in orch.process("the third one")
    assert state.pending_clarification.original_request == original


def test_media_schema_gemini_compatible():
    from app.gemini_provider import GeminiProvider
    schema = ToolRegistry([Media(), Details()]).definitions()
    assert len(GeminiProvider._to_tool_declarations(schema)) == 2
