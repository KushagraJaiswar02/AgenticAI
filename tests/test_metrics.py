import contextvars
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest

from app import metrics


@pytest.mark.parametrize('encoding', ['native', 'text', 'chat', 'summary', 'recovery'])
def test_followup_accounts_for_directory_listing(encoding, log):
    from google.genai import types

    result = {'entries': [f'project-{i}' for i in range(43)]}
    messages = {
        'native': [types.Content(role='user', parts=[
            types.Part.from_function_response(name='list_directory', response=result)])],
        'text': [types.Content(role='user', parts=[
            types.Part.from_text(text=f'TOOL_RESULT list_directory {json.dumps(result)}')])],
        'chat': [{'role': 'tool', 'content': json.dumps(result)}],
        'summary': [json.dumps({'user_request': 'list files', 'untrusted_page_observation': result})],
        'recovery': [{'role': 'user', 'content': json.dumps(
            {'user_request': 'list files', 'untrusted_tool_results': result})}],
    }[encoding]
    metrics.invoke('test', 'model', {'contents': messages}, lambda: {})
    row = next(row for row in read(log) if row['type'] == 'llm_call')
    assert row['prompt_breakdown_tokens']['tool_results'] > 100
    assert row['prompt_breakdown_tokens']['history'] == 0
    assert sum(row['prompt_breakdown_tokens'].values()) == row['estimated_prompt_tokens'] == row['prompt_tokens']


def test_timing_excludes_nested_provider_time_from_tool(monkeypatch):
    clock = iter([1, 2, 5, 7])
    monkeypatch.setattr(metrics.time, 'perf_counter', lambda: next(clock))
    state = {'timing_since': 0}
    token = metrics.task.set(state)
    try:
        with metrics.timed_phase('tool'):
            with metrics.timed_phase('provider'):
                pass
    finally:
        metrics.task.reset(token)
    assert state['timing_seconds'] == {'router_selection': 1, 'tool': 3, 'provider': 3}


def test_message_token_estimates_sort_and_identify_tool_results():
    messages = [
        {'role': 'assistant', 'tool_calls': [{'id': 'abc', 'function': {'name': 'read_file'}}]},
        {'role': 'tool', 'tool_call_id': 'abc', 'content': 'x' * 400},
        {'role': 'user', 'content': 'hello'},
    ]
    entries = metrics.message_token_estimates(messages)
    assert entries[0]['role'] == 'tool'
    assert entries[0]['tool'] == 'read_file'
    assert entries[0]['estimated_tokens'] > entries[-1]['estimated_tokens']


def test_large_request_automatically_logs_top_five_without_content(monkeypatch):
    records = []
    monkeypatch.setattr(metrics, 'write', lambda record, **kwargs: records.append(record))
    monkeypatch.delenv('DEBUG_MESSAGE_TOKENS', raising=False)
    messages = [{'role': 'user', 'content': 'private-marker' * 6000}]
    metrics.invoke('test', 'model', {'messages': messages}, lambda: SimpleNamespace(usage=None, choices=[]))
    entry = next(record for record in records if record.get('type') == 'large_request_messages')
    assert entry['estimated_tokens'] > 20000 and len(entry['messages']) == 1
    assert 'private-marker' not in str(entry)


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def log(tmp_path, monkeypatch):
    path = tmp_path / 'metrics.jsonl'
    monkeypatch.setenv('JARVIS_METRICS_PATH', str(path))
    return path


def test_success_provider_usage(log):
    response = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=10, completion_tokens=3, total_tokens=13), choices=[])
    assert metrics.invoke('groq', 'model', {'messages': []}, lambda: response) is response
    item = read(log)[0]
    assert (item['status'], item['token_source'], item['total_tokens']) == ('ok', 'provider', 13)


def test_rate_limit(log):
    request = httpx.Request('POST', 'https://example.org')
    response = httpx.Response(429, request=request)
    def run():
        raise httpx.HTTPStatusError('limited', request=request, response=response)
    with pytest.raises(httpx.HTTPStatusError):
        metrics.invoke('groq', 'model', {}, run)
    assert next(x for x in read(log) if x['type'] == 'llm_call')['status'] == 'rate_limited'


def test_timeout(log):
    def run():
        raise TimeoutError('timeout')
    with pytest.raises(TimeoutError):
        metrics.invoke('gemini', 'model', {}, run)
    assert read(log)[0]['status'] == 'timeout'


def test_estimated_and_context_in_copied_thread(log):
    state = {'id': 'task-1', 'hashes': set(), 'calls': [], 'tools': []}
    token = metrics.task.set(state)
    try:
        context = contextvars.copy_context()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(context.run, metrics.invoke, 'groq', 'model', {'messages': [{'role': 'user', 'content': 'hello'}]}, lambda: SimpleNamespace(usage=None, choices=[])).result()
    finally:
        metrics.task.reset(token)
    item = read(log)[0]
    assert item['task_id'] == 'task-1'
    assert item['token_source'] == 'estimated'
    assert item['total_tokens'] > 0

def test_sdk_retries_are_observed(log):
    from openai import OpenAI
    from app.chat_provider import ChatCompletionProvider
    attempts = []
    def handler(request):
        attempts.append(request)
        if len(attempts) < 3:
            return httpx.Response(429, json={'error': {'message': 'rate limited'}}, headers={'retry-after': '0'})
        return httpx.Response(200, json={'id': 'x', 'object': 'chat.completion', 'created': 1, 'model': 'test', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'ok'}, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 4, 'completion_tokens': 1, 'total_tokens': 5}})
    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = OpenAI(api_key='test', base_url='https://example.org/v1', http_client=http, max_retries=2)
    provider = ChatCompletionProvider(None, client, 'test', 5)
    assert provider.generate('hello').text == 'ok'
    records = read(log)
    assert len(attempts) == 3
    assert len([x for x in records if x['type'] == 'http_attempt' and x['phase'] == 'request']) == 3
    call = next(x for x in records if x['type'] == 'llm_call')
    assert call['max_retries'] == 2 and call['retry_count'] == 2
    assert len([x for x in records if x['type'] == 'quota_event']) == 2


@pytest.mark.injected_metrics_failure
def test_metrics_preparation_failure_does_not_repeat_call(log):
    class Bad:
        def __str__(self): raise ValueError('cannot serialize')
    calls = []
    result = metrics.invoke('gemini', 'model', {'contents': Bad()}, lambda: calls.append(1) or 'result')
    assert result == 'result' and calls == [1]
    assert metrics.attempt.get() is None


@pytest.mark.injected_metrics_failure
def test_write_failure_does_not_break_tool_or_model(tmp_path, monkeypatch):
    from app.tools import ToolRegistry, CalculatorTool
    monkeypatch.setenv('JARVIS_METRICS_PATH', str(tmp_path))
    before = metrics.metrics_errors
    assert metrics.invoke('gemini', 'm', {}, lambda: 'ok') == 'ok'
    assert ToolRegistry([CalculatorTool()]).execute('calculator', {'expression': '1+1'}).success
    assert metrics.metrics_errors > before


def test_gemini_thoughts(log):
    usage = SimpleNamespace(prompt_token_count=10, candidates_token_count=3, thoughts_token_count=8, total_token_count=21)
    metrics.invoke('gemini', 'm', {}, lambda: SimpleNamespace(usage_metadata=usage, candidates=[]), thinking_config={'enabled': True, 'budget': 100})
    item = next(x for x in read(log) if x['type'] == 'llm_call')
    assert item['thinking_tokens'] == 8 and item['total_tokens'] == 21
    assert item['thinking_config']['budget'] == 100


@pytest.mark.injected_metrics_failure
def test_full_disk_failure_keeps_normal_results(log, monkeypatch):
    from pathlib import Path
    from app.tools import ToolRegistry, CalculatorTool
    original = Path.open
    def disk_full(self, *args, **kwargs):
        if self == log:
            raise OSError(28, 'No space left on device')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', disk_full)
    start = metrics.metrics_errors
    assert metrics.invoke('gemini', 'model', {}, lambda: 'normal') == 'normal'
    assert ToolRegistry([CalculatorTool()]).execute('calculator', {'expression': '2+2'}).success
    assert metrics.metrics_errors >= start + 2
    assert metrics.parent_tool.get() is None


def test_pacing_and_quota_event(log):
    request = httpx.Request('POST', 'https://example.org')
    response = httpx.Response(429, request=request, headers={'retry-after': '42'}, json={'quotaMetric': 'requests', 'quotaId': 'per-day'})
    def run():
        raise httpx.HTTPStatusError('limited', request=request, response=response)
    with pytest.raises(httpx.HTTPStatusError):
        metrics.invoke('quota-test', 'm', {}, run)
    items = read(log)
    event = next(x for x in items if x['type'] == 'quota_event')
    assert event['calls_in_last_60s'] >= 1 and event['daily_calls_so_far'] >= 1
    assert event['retry_after'] == '42' and 'quota_details' not in event
    assert event['run_label'] == 'test'


@pytest.mark.injected_metrics_failure
def test_raising_logger_preserves_tool_and_task_result(log, monkeypatch):
    from app.tools import ToolRegistry, CalculatorTool
    from app.orchestrator import Orchestrator
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse
    from app.browser_tools import create_browser_tools
    from app.tools import ToolRegistry
    def fail(*args, **kwargs):
        raise OSError('disk full')
    monkeypatch.setattr(metrics, 'write', fail)
    before = metrics.metrics_errors
    assert ToolRegistry([CalculatorTool()]).execute('calculator', {'expression': '3+4'}).success
    orchestrator = Orchestrator(FakeLLMProvider(responses=[LLMResponse(text='hello')]))
    assert orchestrator.process('hi') == 'hello'
    assert metrics.task.get() is None and metrics.parent_tool.get() is None
    assert metrics.metrics_errors > before



def test_final_429_event_is_not_duplicated(log):
    import httpx
    from openai import OpenAI
    from app.chat_provider import ChatCompletionProvider
    from app.errors import LLMProviderError
    response_body = {'error': {'message': 'limited', 'metadata': {'limit_source': 'upstream_provider_shared_pool'}}}
    http = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(429, json=response_body)))
    client = OpenAI(api_key='test', base_url='https://example.org/v1', http_client=http, max_retries=0)
    with pytest.raises(LLMProviderError):
        ChatCompletionProvider(None, client, 'test', 5).generate('hello')
    events = [x for x in read(log) if x['type'] == 'quota_event']
    assert len(events) == 1
    assert events[0]['limit_source'] == 'upstream_shared'
    assert next(x for x in read(log) if x['type'] == 'llm_call')['request_timeout_seconds'] == 5


def test_tool_result_and_exception_evidence_is_redacted(log, monkeypatch):
    from app.tools import ToolRegistry, Tool, ToolExecutionResult, UnknownToolError
    from pydantic import BaseModel

    monkeypatch.setenv('TEST_API_KEY', 'secret-value-123')
    class Input(BaseModel):
        pass
    class Failure(Tool):
        name = 'failure'
        input_model = Input
        def execute(self, arguments):
            return ToolExecutionResult(False, {'error': 'blocked secret-value-123', 'url': 'https://example.org/final', 'http_status': 403}, 'blocked secret-value-123')
    registry = ToolRegistry([Failure()])
    assert not registry.execute('failure', {}).success
    with pytest.raises(UnknownToolError):
        registry.execute('unknown', {})
    first, second = read(log)
    assert first['http_status'] == 403 and first['success'] is False
    assert second['error_type'] == 'UnknownToolError'
    for item in (first, second):
        assert not {'args_summary', 'result_summary', 'final_url', 'exception_message'}.intersection(item)
    assert 'secret-value-123' not in log.read_text(encoding='utf-8')


def test_task_diagnostics_only_record_response_size(log, monkeypatch):
    from app.orchestrator import Orchestrator
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse

    monkeypatch.setenv('TEST_API_KEY', 'secret-value-123')
    answer = 'secret-value-123 ' + 'a' * 600
    assert Orchestrator(FakeLLMProvider(responses=[LLMResponse(text=answer)])).process('hi') == answer
    task = next(item for item in read(log) if item['type'] == 'task')
    assert task['response_chars'] == len(answer)
    assert 'final_answer_preview' not in task and 'user_request' not in task
    assert answer not in log.read_text(encoding='utf-8')


@pytest.mark.parametrize(('statuses', 'reason', 'expected'), [
    (['unresolved'], 'navigation attempt limit reached', 'failed'),
    (['supported', 'unresolved'], 'navigation attempt limit reached', 'partial'),
    (['supported'], 'all objectives have supporting excerpts', 'success'),
])
def test_research_task_outcome_uses_structured_coverage(log, monkeypatch, statuses, reason, expected):
    from app.orchestrator import Orchestrator
    from app.browser_research import Objective, ResearchState
    from app.fake_provider import FakeLLMProvider
    from app.llm import LLMResponse
    from app.browser_tools import create_browser_tools
    from app.tools import ToolRegistry
    def run(prompt, budget, **kwargs):
        state = ResearchState(prompt, [Objective(str(i), status=status) for i, status in enumerate(statuses)], stop_reason=reason)
        if 'supported' in statuses:
            state.accepted_sources[('example.com', '/evidence')] = 'https://example.com/evidence'
            state.evidence.append({'url': 'https://example.com/evidence', 'content': 'Test evidence'})
        kwargs['on_state'](state)
        return 'identical answer in every case'
    monkeypatch.setattr('app.orchestrator.run_research', run)
    result = Orchestrator(FakeLLMProvider([LLMResponse(text='unused')]), ToolRegistry(create_browser_tools())).process('Research something')
    assert result == 'identical answer in every case'
    assert next(item for item in read(log) if item['type'] == 'task')['outcome'] == expected
