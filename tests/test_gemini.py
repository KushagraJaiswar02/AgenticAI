from types import SimpleNamespace

import pytest

from app.config import Settings
from app.errors import InvalidProviderResponseError, LLMProviderError
from app.gemini_provider import GeminiProvider
from app.llm import ToolCall, ToolDefinition


class FakeModels:
    def __init__(self, result=None, error=None, results=None):
        self.result = result
        self.error = error
        self.results = list(results or [])
        self.last_kwargs = None
        self.calls = []

    def generate_content(self, **kwargs):
        self.last_kwargs = kwargs
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        if self.results:
            return self.results.pop(0)
        return self.result


def provider(models) -> GeminiProvider:
    client = SimpleNamespace(models=models)
    settings = Settings(
        llm_provider="gemini",
        gemini_api_key="test-key",
        gemini_model="test-model",
    )
    return GeminiProvider(settings, client=client)


def test_gemini_provider_creation() -> None:
    assert provider(FakeModels(SimpleNamespace(text="ok")))._model == "test-model"


def test_gemini_response_is_normalized() -> None:
    models = FakeModels(SimpleNamespace(text=" hello "))
    result = provider(models).generate("hello")
    assert result.text == "hello"
    assert models.last_kwargs["model"] == "test-model"
    assert models.last_kwargs["contents"] == "hello"


def test_empty_gemini_research_synthesis_reaches_report_validation():
    from app import metrics
    from app.research_budget import ResearchBudget, ResearchLimits, active_research
    from app.research_synthesis import validate_synthesis

    llm = provider(FakeModels(SimpleNamespace(text=None)))
    research = active_research.set(ResearchBudget(ResearchLimits()))
    purpose = metrics.purpose.set("summarizer")
    try:
        answer = llm.generate("Research evidence", tools=[])
        assert validate_synthesis(answer.text, {})[1][0].code == "empty_output"
    finally:
        metrics.purpose.reset(purpose)
        active_research.reset(research)


def test_gemini_native_function_call_is_normalized() -> None:
    function_call = SimpleNamespace(name="weather", args={"location": "Ujjain"})
    part = SimpleNamespace(function_call=function_call, thought_signature=b"signature")
    model_content = SimpleNamespace(role="model", parts=[part])
    candidate = SimpleNamespace(content=model_content)
    models = FakeModels(SimpleNamespace(text=None, candidates=[candidate]))
    llm = provider(models)

    result = llm.generate(
        "what's the weather in ujjain?",
        tools=[
            ToolDefinition(
                name="weather",
                description="Get weather.",
                parameters={
                    "type": "object",
                    "properties": {"location": {"type": "string"}},
                    "required": ["location"],
                },
            )
        ],
    )

    assert result.tool_call == ToolCall(name="weather", arguments={"location": "Ujjain"})
    assert result.text == ""
    assert models.last_kwargs["config"] is not None
    assert llm._pending_tool_context is model_content


def test_gemini_textual_tool_call_is_normalized() -> None:
    models = FakeModels(SimpleNamespace(text='TOOL_CALL read_file {"path":"quant.txt"}'))
    result = provider(models).generate(
        "read that file",
        tools=[ToolDefinition("read_file", "Read a file", {"type": "object"})],
    )

    assert result.tool_call == ToolCall(name="read_file", arguments={"path": "quant.txt"})
    assert result.text == ""


def test_gemini_textual_tool_call_supports_multiple_arguments() -> None:
    models = FakeModels(SimpleNamespace(text='TOOL_CALL write_file {"path":"quant.txt","content":"hello"}'))
    result = provider(models).generate(
        "write the file",
        tools=[ToolDefinition("write_file", "Write a file", {"type": "object"})],
    )

    assert result.tool_call == ToolCall(name="write_file", arguments={"path": "quant.txt", "content": "hello"})


def test_gemini_textual_tool_call_uses_existing_continuation_path() -> None:
    models = FakeModels(results=[
        SimpleNamespace(text='TOOL_CALL read_file {"path":"quant.txt"}'),
        SimpleNamespace(text="quant"),
    ])
    llm = provider(models)
    tools = [ToolDefinition("read_file", "Read a file", {"type": "object"})]

    initial = llm.generate("read that file", tools=tools)
    final = llm.generate(
        "read that file",
        tools=tools,
        tool_call=initial.tool_call,
        tool_result={"path": "quant.txt", "content": "quant"},
    )

    assert initial.tool_call == ToolCall(name="read_file", arguments={"path": "quant.txt"})
    assert final.text == "quant"
    assert len(models.calls) == 2


def test_gemini_textual_unknown_tool_is_safe_text() -> None:
    text = 'TOOL_CALL destroy_everything {"x":1}'
    result = provider(FakeModels(SimpleNamespace(text=text))).generate(
        "hello",
        tools=[ToolDefinition("read_file", "Read a file", {"type": "object"})],
    )

    assert result.tool_call is None
    assert result.text == text


@pytest.mark.parametrize("text", [
    "TOOL_CALL read_file {bad json}",
    'TOOL_CALL read_file ["quant.txt"]',
])
def test_gemini_textual_tool_call_rejects_invalid_arguments(text: str) -> None:
    with pytest.raises(InvalidProviderResponseError):
        provider(FakeModels(SimpleNamespace(text=text))).generate(
            "read that file",
            tools=[ToolDefinition("read_file", "Read a file", {"type": "object"})],
        )


def test_gemini_prose_containing_tool_call_is_not_parsed() -> None:
    text = 'Here is an example of TOOL_CALL read_file {"path":"quant.txt"}'
    result = provider(FakeModels(SimpleNamespace(text=text))).generate(
        "explain tool calls",
        tools=[ToolDefinition("read_file", "Read a file", {"type": "object"})],
    )

    assert result.tool_call is None
    assert result.text == text


def test_gemini_malformed_function_call_is_rejected() -> None:
    function_call = SimpleNamespace(name="weather", args="location=Ujjain")
    part = SimpleNamespace(function_call=function_call)
    candidate = SimpleNamespace(content=SimpleNamespace(parts=[part]))
    with pytest.raises(InvalidProviderResponseError, match="malformed function call"):
        provider(FakeModels(SimpleNamespace(text=None, candidates=[candidate]))).generate("hello")


def test_gemini_tool_result_uses_native_content_sequence() -> None:
    function_call = SimpleNamespace(name="weather", args={"location": "Ujjain"})
    original_part = SimpleNamespace(function_call=function_call, thought_signature=b"signature")
    original_model_content = SimpleNamespace(role="model", parts=[original_part])
    first_response = SimpleNamespace(
        text=None,
        candidates=[SimpleNamespace(content=original_model_content)],
    )
    final_response = SimpleNamespace(text="It is sunny in Ujjain.")
    models = FakeModels(results=[first_response, final_response])
    llm = provider(models)
    initial = llm.generate(
        "what's the weather in ujjain?",
        tools=[ToolDefinition(name="weather", description="Get weather.", parameters={})],
    )
    assert initial.tool_call == ToolCall(name="weather", arguments={"location": "Ujjain"})
    assert llm._pending_tool_context is original_model_content

    result = llm.generate(
        "what's the weather in ujjain?",
        tool_call=ToolCall(name="weather", arguments={"location": "Ujjain"}),
        tool_result={"location": "Ujjain", "temperature_c": 27},
    )

    assert result.text == "It is sunny in Ujjain."
    contents = models.last_kwargs["contents"]
    assert isinstance(contents, list)
    assert len(contents) == 3
    assert contents[0].role == "user"
    assert contents[1] is original_model_content
    assert contents[2].role == "user"
    assert contents[2].parts[0].function_response.name == "weather"
    assert llm._pending_tool_context is None


def test_gemini_pending_tool_context_is_not_reused_for_unrelated_request() -> None:
    function_call = SimpleNamespace(name="weather", args={"location": "Ujjain"})
    model_content = SimpleNamespace(
        role="model",
        parts=[SimpleNamespace(function_call=function_call, thought_signature=b"signature")],
    )
    first_response = SimpleNamespace(
        text=None,
        candidates=[SimpleNamespace(content=model_content)],
    )
    second_response = SimpleNamespace(text="Hello there.")
    models = FakeModels(results=[first_response, second_response])
    llm = provider(models)

    initial = llm.generate("weather in ujjain")
    assert initial.tool_call is not None
    unrelated = llm.generate("hello")

    assert unrelated.text == "Hello there."
    with pytest.raises(InvalidProviderResponseError, match="context is no longer available"):
        llm.generate(
            "weather in ujjain",
            tool_call=initial.tool_call,
            tool_result={"temperature_c": 27},
        )


def test_gemini_preserves_multiple_sequential_function_calls() -> None:
    def response(name, args):
        call = SimpleNamespace(name=name, args=args)
        content = SimpleNamespace(role="model", parts=[SimpleNamespace(function_call=call)])
        return SimpleNamespace(text=None, candidates=[SimpleNamespace(content=content)])

    models = FakeModels(results=[
        response("search_files", {"root": "workspace", "pattern": "config.json"}),
        response("read_file", {"path": "config.json"}),
        SimpleNamespace(text="The configuration is valid."),
    ])
    llm = provider(models)
    first = llm.generate("find config", tools=[ToolDefinition(name="search_files", description="Search", parameters={})])
    second = llm.generate("find config", tool_call=first.tool_call, tool_result={"matches": ["config.json"]})
    final = llm.generate("find config", tool_call=second.tool_call, tool_result={"content": "{}"})
    assert first.tool_call.name == "search_files"
    assert second.tool_call.name == "read_file"
    assert final.text == "The configuration is valid."


def test_gemini_failure_is_structured() -> None:
    with pytest.raises(LLMProviderError, match="Gemini request failed"):
        provider(FakeModels(error=RuntimeError("quota exhausted"))).generate("hello")


def test_gemini_malformed_response_is_rejected() -> None:
    with pytest.raises(InvalidProviderResponseError, match="invalid response"):
        provider(FakeModels(SimpleNamespace(text=None))).generate("hello")


def test_function_schema_drops_unsupported_extra_properties_without_mutating():
    from app.gemini_provider import GeminiProvider
    from app.llm import ToolDefinition
    schema = {"type": "object", "additionalProperties": False,
              "properties": {"nested": {"type": "object", "additionalProperties": False,
                                         "properties": {"target": {"type": "string", "enum": ["app", "brave"]}}}}}
    definition = ToolDefinition(name="sample", description="example", parameters=schema)
    declaration = GeminiProvider._to_tool_declarations([definition])[0]
    converted = declaration.model_dump(by_alias=True, exclude_none=True)
    assert "additionalProperties" not in str(converted) and "additional_properties" not in str(converted)
    assert schema["additionalProperties"] is False
    assert converted["parameters"]["properties"]["nested"]["properties"]["target"]["enum"] == ["app", "brave"]
