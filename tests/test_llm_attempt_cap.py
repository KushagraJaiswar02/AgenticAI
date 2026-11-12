import pytest
from app import llm_attempt_cap as cap
from app import metrics
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.provider_manager import ProviderManager
from app.errors import LLMProviderError
from app.tools import ToolRegistry, CalculatorTool


class Provider:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.sent = 0
    def generate(self, prompt, tools=None, **kwargs):
        def request():
            self.sent += 1
            result = next(self.responses)
            if isinstance(result, Exception):
                raise result
            return result
        return cap.perform(request, uses_hook=False)


def test_cap_stops_and_resets_next_task(monkeypatch, tmp_path):
    monkeypatch.setenv('JARVIS_MAX_LLM_ATTEMPTS_PER_TASK', '1')
    monkeypatch.setenv('JARVIS_METRICS_PATH', str(tmp_path / 'metrics.jsonl'))
    provider = Provider([LLMResponse(tool_call=ToolCall(name='calculator', arguments={'expression': '1+1'})), LLMResponse(text='normal')])
    orch = Orchestrator(provider, tool_registry=ToolRegistry([CalculatorTool()]))
    assert orch.process('calculate 1+1') == 'Stopped: this task reached its LLM call limit'
    assert provider.sent == 1
    assert orch.process('hello') == 'normal'
    assert provider.sent == 2
    import json
    records = [json.loads(x) for x in (tmp_path / 'metrics.jsonl').read_text().splitlines()]
    event = next(x for x in records if x['type'] == 'call_cap_hit')
    task = next(x for x in records if x['type'] == 'task' and x['task_id'] == event['task_id'])
    assert event['count'] == 1 and task['outcome'] == 'failed'


def test_fallback_counts_toward_cap(monkeypatch):
    monkeypatch.setenv('JARVIS_MAX_LLM_ATTEMPTS_PER_TASK', '1')
    first = Provider([LLMProviderError('failed')]); second = Provider([LLMResponse(text='unused')])
    orch = Orchestrator(ProviderManager([('one', first), ('two', second)]))
    assert orch.process('hello') == 'Stopped: this task reached its LLM call limit'
    assert first.sent == 1 and second.sent == 0


def test_normal_task_no_cap_event(monkeypatch, tmp_path):
    monkeypatch.setenv('JARVIS_METRICS_PATH', str(tmp_path / 'metrics.jsonl'))
    provider = Provider([LLMResponse(text='done')])
    assert Orchestrator(provider).process('hello') == 'done'
    assert 'call_cap_hit' not in (tmp_path / 'metrics.jsonl').read_text()


def test_sdk_retry_attempts_obey_cap(monkeypatch):
    import httpx
    from openai import OpenAI
    from app.chat_provider import ChatCompletionProvider
    monkeypatch.setenv('JARVIS_MAX_LLM_ATTEMPTS_PER_TASK', '2')
    attempts = []
    def respond(request):
        attempts.append(request)
        return httpx.Response(429, headers={'retry-after': '0'}, json={'error': {'message': 'limited'}})
    client = OpenAI(api_key='test', base_url='https://example.org/v1', max_retries=4, http_client=httpx.Client(transport=httpx.MockTransport(respond)))
    provider = ChatCompletionProvider(None, client, 'test', 5)
    assert Orchestrator(provider).process('hello') == 'Stopped: this task reached its LLM call limit'
    assert len(attempts) == 2


@pytest.mark.injected_metrics_failure
def test_cap_enforced_even_if_metrics_writer_fails(monkeypatch):
    monkeypatch.setenv('JARVIS_MAX_LLM_ATTEMPTS_PER_TASK', '1')
    def bad_write(*args, **kwargs):
        raise OSError('disk full')
    monkeypatch.setattr(metrics, 'write', bad_write)
    provider = Provider([LLMResponse(tool_call=ToolCall(name='calculator', arguments={'expression': '1+1'}))])
    assert Orchestrator(provider, tool_registry=ToolRegistry([CalculatorTool()])).process('calculate 1+1') == 'Stopped: this task reached its LLM call limit'
    assert provider.sent == 1


def test_gemini_sdk_retries_obey_cap(monkeypatch):
    import httpx
    from google import genai
    from google.genai import types
    from app.config import Settings
    from app.gemini_provider import GeminiProvider
    monkeypatch.setenv('JARVIS_MAX_LLM_ATTEMPTS_PER_TASK', '2')
    attempts = []
    def respond(request):
        attempts.append(request)
        return httpx.Response(429, json={'error': {'code': 429, 'message': 'limited', 'status': 'RESOURCE_EXHAUSTED'}})
    http = httpx.Client(transport=httpx.MockTransport(respond))
    client = genai.Client(api_key='test', http_options=types.HttpOptions(httpx_client=http, retry_options=types.HttpRetryOptions(attempts=4, initial_delay=0.001)))
    provider = GeminiProvider(Settings(gemini_api_key='test'), client=client)
    assert provider._cap_hook
    assert Orchestrator(provider).process('hello') == 'Stopped: this task reached its LLM call limit'
    assert len(attempts) == 2
