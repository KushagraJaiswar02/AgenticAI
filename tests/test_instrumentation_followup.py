import sys
from types import SimpleNamespace

import pytest

from app import metrics
from scripts import run_research_batch as runner
from tools.metrics_report import verdict


def test_preflight_playwright_missing_aborts_before_tasks(monkeypatch, capsys):
    import app.config
    monkeypatch.setattr(app.config, 'load_settings', lambda: SimpleNamespace(gemini_api_key='key'))
    monkeypatch.setitem(sys.modules, 'playwright', None)
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', None)
    monkeypatch.setattr(sys, 'argv', ['runner'])
    monkeypatch.setattr(runner.subprocess, 'Popen', lambda *a, **k: pytest.fail('task started'))
    assert runner.main() == 2
    assert 'No tasks were run' in capsys.readouterr().err


def test_stop_rules():
    fallback = {'type': 'quota_event', 'provider': 'openrouter'}
    gemini = {'type': 'quota_event', 'provider': 'gemini'}
    assert not runner.should_stop_for_quota(fallback)
    assert runner.should_stop_for_quota(fallback, True)
    assert runner.should_stop_for_quota(gemini)
    assert runner.all_providers_failed([{'type': 'llm_call', 'status': 'timeout'}, {'type': 'llm_call', 'status': 'error'}])
    assert not runner.all_providers_failed([{'type': 'llm_call', 'status': 'timeout'}, {'type': 'llm_call', 'status': 'ok'}])


def test_limit_source():
    assert metrics.classify_limit_source('upstream_provider_shared_pool') == 'upstream_shared'
    assert metrics.classify_limit_source('Your project exceeded quota') == 'own_quota'
    assert metrics.classify_limit_source('rate limited') == 'unknown'


def test_verdict_insufficient_and_suspect(capsys):
    tasks = [{'user_request': 'Research this', 'tool_call_count': 1, 'llm_call_count': 5} for _ in range(8)]
    calls = [{'provider': 'gemini', 'purpose': 'planner', 'status': 'ok', 'total_tokens': 100, 'token_source': 'provider', 'prompt_tokens': 90, 'completion_tokens': 10} for _ in range(8)]
    verdict(tasks[:7], calls, [], 8, None)
    assert 'insufficient data' in capsys.readouterr().out
    verdict(tasks, calls, [], 8, 15)
    output = capsys.readouterr().out
    assert 'hidden calls' in output and 'gap=7' in output
    verdict(tasks, calls, [], 20, 108, 100)
    assert 'gap=0' in capsys.readouterr().out


def test_outcomes_for_tool_results():
    from app.metrics import tool_outcome
    assert tool_outcome([], 'success') == 'success'
    assert tool_outcome([{'success': False}], 'success') == 'failed'
    assert tool_outcome([{'success': False}, {'success': True}], 'success') == 'partial'
    assert tool_outcome([{'success': True}], 'partial') == 'success'
    assert tool_outcome([{'success': True}], 'cancelled') == 'cancelled'


def test_report_with_fake_log(tmp_path, monkeypatch, capsys):
    import json
    from datetime import datetime, timezone
    from tools import metrics_report
    timestamp = datetime.now(timezone.utc).isoformat()
    records = []
    for i in range(8):
        task_id = str(i)
        records.append({'type': 'task', 'task_id': task_id, 'user_request': 'Research something', 'tool_call_count': 1, 'llm_call_count': 4, 'total_tokens': 110, 'total_duration_ms': 5, 'outcome': 'success', 'run_label': 'batch'})
        records.append({'type': 'llm_call', 'task_id': task_id, 'call_id': task_id, 'ts': timestamp, 'provider': 'gemini', 'purpose': 'planner', 'status': 'ok', 'prompt_tokens': 100, 'completion_tokens': 10, 'total_tokens': 110, 'token_source': 'provider', 'latency_ms': 5, 'prompt_hash': task_id, 'prompt_breakdown_tokens': dict.fromkeys(('system_prompt', 'history', 'tool_schemas', 'user_input', 'tool_results'), 0), 'run_label': 'batch'})
    path = tmp_path / 'fake.jsonl'; path.write_text(''.join(json.dumps(x) + '\n' for x in records))
    monkeypatch.setenv('JARVIS_METRICS_PATH', str(path))
    monkeypatch.setattr(sys, 'argv', ['report', '--label', 'batch', '--dashboard-count', '15'])
    metrics_report.main()
    output = capsys.readouterr().out
    assert 'gap=7' in output and 'hidden calls' in output


def test_prompt_overhead_uses_count_api(monkeypatch, capsys):
    from tools import prompt_overhead
    values = iter([2, 22, 12, 32])
    client = SimpleNamespace(models=SimpleNamespace(count_tokens=lambda **kwargs: SimpleNamespace(total_tokens=next(values))))
    monkeypatch.setattr(prompt_overhead, 'load_settings', lambda: SimpleNamespace(gemini_api_key='key', gemini_model='model'))
    monkeypatch.setattr(prompt_overhead.genai, 'Client', lambda **kwargs: client)
    monkeypatch.setattr(prompt_overhead, 'schemas', lambda settings: [])
    assert prompt_overhead.main() == 0
    text = capsys.readouterr().out
    assert 'Tool schemas alone: 10' in text
    assert 'unverified' in text


