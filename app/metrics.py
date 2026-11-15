from __future__ import annotations

import contextvars
from contextlib import contextmanager
import atexit
from collections import deque
import hashlib
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.provider_failures import classify_failure

ROOT = Path(__file__).resolve().parents[1]
metrics_path = ROOT / 'logs' / 'jarvis_metrics.jsonl'
LARGE_REQUEST_TOKEN_THRESHOLD = 20000
metrics_errors = 0
_windows = {}
task = contextvars.ContextVar('metrics_task', default=None)
purpose = contextvars.ContextVar('metrics_purpose', default='other')
parent_call = contextvars.ContextVar('metrics_parent_call', default=None)
parent_tool = contextvars.ContextVar('metrics_parent_tool', default=None)
fallback = contextvars.ContextVar('metrics_fallback', default=None)
attempt = contextvars.ContextVar('metrics_attempt', default=None)
_lock = threading.RLock()


def now():
    return datetime.now(timezone.utc).isoformat()


def redact(value):
    value = str(value)
    for key, secret in os.environ.items():
        if secret and len(secret) >= 8 and re.search(r'(?i)(api.?key|token|secret|password|authorization)', key):
            value = value.replace(secret, '[REDACTED]')
    value = re.sub(r'(?i)(bearer\s+)[\w.\-]+', r'\1[REDACTED]', value)
    value = re.sub(r'(?i)((?:api[_-]?key|access[_-]?token|authorization|secret|password)\s*["\']?\s*[:=]\s*["\']?)[^\s,}"\']+', r'\1[REDACTED]', value)
    value = re.sub(r'\b(?:sk-|AIza)[A-Za-z0-9_-]{12,}', '[REDACTED]', value)
    return value


def count_error():
    global metrics_errors
    with _lock:
        metrics_errors += 1


def _print_errors():
    if metrics_errors:
        try:
            print(f"JARVIS metrics errors: {metrics_errors}")
        except Exception:
            pass


atexit.register(_print_errors)


def write(record, *, debug=False):
    try:
        path = Path(os.environ.get('JARVIS_METRICS_PATH', str(metrics_path)))
        path = path.with_name('jarvis_prompts_debug.jsonl') if debug else path
        record = {**record, 'run_label': os.environ.get('JARVIS_METRICS_LABEL', 'live')}
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8') as output:
                output.write(json.dumps(record, ensure_ascii=True, default=str) + '\n')
    except Exception:
        count_error()


def estimate(value):
    if not value:
        return 0
    return (len(json.dumps(value, ensure_ascii=False, default=str)) + 3) // 4


@contextmanager
def timed_phase(phase):
    ctx = task.get()
    if ctx is None:
        yield
        return
    previous = ctx.get('timing_phase', 'router_selection')
    totals = ctx.setdefault('timing_seconds', {})
    started = time.perf_counter()
    totals[previous] = totals.get(previous, 0) + started - ctx.get('timing_since', started)
    ctx.update(timing_phase=phase, timing_since=started)
    try:
        yield
    finally:
        ended = time.perf_counter()
        totals[phase] = totals.get(phase, 0) + ended - ctx['timing_since']
        ctx.update(timing_phase=previous, timing_since=ended)


def prompt_breakdown(payload):
    messages = payload.get('messages', payload.get('contents', []))
    messages = messages if isinstance(messages, list) else [messages]
    parts = dict(system_prompt=[], history=[], tool_schemas=payload.get('tools', []),
                 user_input=[], tool_results=[])
    last_user = None
    for message in messages:
        if hasattr(message, 'model_dump'):
            message = message.model_dump(exclude_none=True)
        role = message.get('role') if isinstance(message, dict) else 'user'
        segments = message.get('parts', []) if isinstance(message, dict) else []
        texts = ([message.get('content')] + [part.get('text') for part in segments]
                 if isinstance(message, dict) else [message])
        result = role == 'tool' or any('function_response' in part for part in segments)
        for value in texts:
            if not isinstance(value, str):
                continue
            result |= value.startswith('TOOL_RESULT ')
            if value.startswith('{"user_request":'):
                try:
                    envelope = json.loads(value)
                except ValueError:
                    continue
                result |= isinstance(envelope, dict) and bool(
                    envelope.keys() & {'untrusted_tool_results', 'untrusted_page_observation'})
        if role == 'system':
            parts['system_prompt'].append(message)
        elif result:
            parts['tool_results'].append(message)
        elif role == 'user':
            if last_user is not None:
                parts['history'].append(last_user)
            last_user = message
        else:
            parts['history'].append(message)
    if last_user is not None:
        parts['user_input'].append(last_user)
    if payload.get('system_instruction'):
        parts['system_prompt'].append(payload['system_instruction'])
    return {key: estimate(value) for key, value in parts.items()}


def message_token_estimates(messages):
    """Estimate each serialized message without logging its contents."""
    calls = {}
    entries = []
    for index, message in enumerate(messages):
        data = message.model_dump(exclude_none=True) if hasattr(message, 'model_dump') else message
        if isinstance(data, dict):
            role = data.get('role', 'unknown')
            name = data.get('tool_name') or data.get('name')
            for call in data.get('tool_calls') or []:
                if isinstance(call, dict):
                    calls[call.get('id')] = (call.get('function') or {}).get('name')
            name = name or calls.get(data.get('tool_call_id'))
            for part in data.get('parts') or []:
                if isinstance(part, dict):
                    function = part.get('function_response') or part.get('function_call')
                    if isinstance(function, dict):
                        name = name or function.get('name')
                    content = part.get('text')
                    if isinstance(content, str):
                        match = re.match(r'TOOL_(?:CALL|RESULT)\s+(\S+)', content)
                        name = name or (match.group(1) if match else None)
            content = data.get('content')
            if isinstance(content, str):
                match = re.match(r'TOOL_(?:CALL|RESULT)\s+(\S+)', content)
                name = name or (match.group(1) if match else None)
        else:
            role, name = ('user', None) if isinstance(data, str) else ('unknown', None)
        entries.append({'index': index, 'role': role, 'tool': name, 'estimated_tokens': estimate(data)})
    return sorted(entries, key=lambda entry: entry['estimated_tokens'], reverse=True)


def invoke(provider, model, payload, operation, *, max_retries=None, thinking_config=None, timeout=None):
    state = {"called": False, "result": None, "error": None}
    def run():
        state["called"] = True
        try:
            with timed_phase('provider'):
                state["result"] = operation()
            return state["result"]
        except BaseException as exc:
            state["error"] = exc
            raise
    outer_token = attempt.set(attempt.get())
    try:
        return _invoke(provider, model, payload, run, max_retries=max_retries, thinking_config=thinking_config, timeout=timeout)
    except BaseException as exc:
        if state["error"] is exc:
            raise
        count_error()
        if state["error"] is not None:
            raise state["error"].with_traceback(state["error"].__traceback__)
        if state["called"]:
            return state["result"]
        with timed_phase('provider'):
            return operation()
    finally:
        attempt.reset(outer_token)


def _invoke(provider, model, payload, operation, *, max_retries=None, thinking_config=None, timeout=None):
    started = time.perf_counter()
    call_id = str(uuid.uuid4())
    ctx = task.get()
    messages = payload.get('messages', payload.get('contents', []))
    messages = messages if isinstance(messages, list) else [messages]
    if os.getenv('DEBUG_MESSAGE_TOKENS', '').lower() in ('1', 'true', 'yes'):
        print('JARVIS message token estimates: ' + json.dumps(message_token_estimates(messages)))
    breakdown = prompt_breakdown(payload)
    estimated_prompt_tokens = sum(breakdown.values())
    if sum(breakdown.values()) > LARGE_REQUEST_TOKEN_THRESHOLD:
        write({'type': 'large_request_messages', 'ts': now(), 'call_id': call_id,
               'task_id': ctx['id'] if ctx else None, 'provider': provider,
               'estimated_tokens': sum(breakdown.values()),
               'messages': message_token_estimates(messages)[:5]})
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    duplicate = bool(ctx and digest in ctx['hashes'])
    if ctx:
        ctx['hashes'].add(digest)
    # TODO: Gemini prompt-component estimates do not reflect the exact serialized request.
    record = dict(type='llm_call', ts=now(), task_id=ctx['id'] if ctx else None, call_id=call_id,
                  parent_call_id=parent_call.get(), purpose=purpose.get(), provider=provider, model=model, request_timeout_seconds=timeout,
                  is_local=provider.lower() == 'ollama', prompt_breakdown_tokens=breakdown,
                  prompt_hash=digest, possible_redundant_call=duplicate, max_retries=max_retries,
                  retry_count=None, fallback_from=fallback.get(), time_to_first_token_ms=None,
                  estimated_prompt_tokens=estimated_prompt_tokens,
                  http_status=None, error_type=None, error_message=None, finish_reason=None,
                  tool_calls_requested=[], token_source='estimated', prompt_tokens=sum(breakdown.values()),
                  completion_tokens=None, total_tokens=None, thinking_tokens=None, thinking_config=thinking_config, status='error')
    with _lock:
        current = time.monotonic()
        if provider not in _windows:
            _windows[provider] = _load_recent_calls(provider, current)
        window = _windows[provider]
        while window and current - window[0][0] >= 60:
            window.popleft()
        record['calls_in_last_60s'] = len(window) + 1
        record['tokens_in_last_60s'] = sum(item[1] for item in window)
        window.append([current, 0])
        window_entry = window[-1]
    record['calls_so_far_in_task'] = len(ctx['calls']) + 1 if ctx else None
    result = None
    cap_blocked = False
    attempt_state = {"call_id": call_id, "provider": provider, "count": 0, "record": record}
    attempt_token = attempt.set(attempt_state)
    try:
        result = operation()
        try:
            data = result.json() if provider.lower() == 'ollama' and hasattr(result, 'json') and getattr(result, 'status_code', 500) < 400 else result
            usage = data.get('usage', {}) if isinstance(data, dict) else getattr(data, 'usage', None)
            def field(obj, key):
                return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
            pt = field(data, 'prompt_eval_count') if provider.lower() == 'ollama' else field(usage, 'prompt_tokens') or field(usage, 'prompt_token_count')
            ct = field(data, 'eval_count') if provider.lower() == 'ollama' else field(usage, 'completion_tokens') or field(usage, 'candidates_token_count')
            if provider.lower() == 'gemini':
                usage = getattr(data, 'usage_metadata', None)
                pt, ct = field(usage, 'prompt_token_count'), field(usage, 'candidates_token_count')
                record['thinking_tokens'] = field(usage, 'thoughts_token_count')
            if pt is not None:
                record.update(prompt_tokens=pt, completion_tokens=ct, total_tokens=field(usage, 'total_tokens') or field(usage, 'total_token_count') or (pt + ct if ct is not None else None), token_source='provider')
            else:
                record['completion_tokens'] = estimate(data)
                record['total_tokens'] = record['prompt_tokens'] + record['completion_tokens']
            record['http_status'] = getattr(result, 'status_code', None)
            if record['http_status'] and record['http_status'] >= 400:
                record['status'] = 'rate_limited' if record['http_status'] == 429 else 'error'
            else:
                record['status'] = 'ok'
            if isinstance(data, dict):
                record['finish_reason'] = data.get('done_reason')
                record['tool_calls_requested'] = [c.get('function', {}).get('name') for c in (data.get('message') or {}).get('tool_calls', [])]
            else:
                choices = getattr(data, 'choices', None) or getattr(data, 'candidates', None) or []
                if choices:
                    record['finish_reason'] = str(getattr(choices[0], 'finish_reason', None))
                    msg = getattr(choices[0], 'message', None)
                    record['tool_calls_requested'] = [getattr(getattr(c, 'function', None), 'name', None) for c in getattr(msg, 'tool_calls', None) or []]
        except Exception:
            count_error()
        return result
    except BaseException as exc:
        from app.llm_attempt_cap import CallCapReached
        if isinstance(exc, CallCapReached):
            cap_blocked = True
            raise
        failure = classify_failure(provider, model, exc)
        record.update(status={'daily_quota': 'quota_exhausted', 'rate_limit': 'rate_limited', 'timeout': 'timeout'}.get(failure.category, 'error'), http_status=failure.status, error_type=type(exc).__name__, error_message=redact(exc) if failure.status == 429 else redact(exc)[:300])
        if failure.status == 429:
            quota_event(record, exc)
        raise
    finally:
        attempt.reset(attempt_token)
        if cap_blocked and not attempt_state['count']:
            with _lock:
                try:
                    window.remove(window_entry)
                except ValueError:
                    pass
        else:
            if cap_blocked:
                record['error_type'] = 'CallCapReached'
                record['error_message'] = 'Task LLM attempt limit reached during retries'
                pending = attempt_state.get('pending_quota')
                if pending is not None:
                    record['status'] = 'rate_limited'
                    record['http_status'] = 429
                    quota_event(record, None, response=pending)
            if attempt_state['count']:
                record['retry_count'] = attempt_state['count'] - 1
            record['latency_ms'] = round((time.perf_counter() - started) * 1000, 2)
            with _lock:
                window_entry[1] = record.get('total_tokens') or 0
            if record['status'] == 'rate_limited':
                quota_event(record, None, response=result)
            if ctx:
                ctx['calls'].append(record)
                ctx['last_call_id'] = call_id
            write(record)
            try:
                budgets = json.loads((ROOT / 'metrics_budgets.json').read_text(encoding='utf-8'))
                budget = budgets.get(purpose.get())
                if budget is not None and record['prompt_tokens'] > budget:
                    write(dict(type='budget_warning', ts=now(), task_id=record['task_id'], call_id=call_id, purpose=purpose.get(), budget=budget, prompt_tokens=record['prompt_tokens'], prompt_breakdown_tokens=breakdown))
                    print(f"JARVIS metrics: {purpose.get()} prompt {record['prompt_tokens']} tokens exceeds {budget}; breakdown={breakdown}")
            except Exception:
                pass
            if purpose.get() != 'youtube_perception_summary' and os.getenv('DEBUG_LOG_FULL_PROMPTS', '').lower() in ('1', 'true', 'yes'):
                write(dict(ts=now(), call_id=call_id, prompt=redact(json.dumps(payload, default=str)), response=redact(str(result))), debug=True)


def http_request(request):
    try:
        state = attempt.get()
        if state is not None:
            if state.get("pending_quota") is not None:
                quota_event(dict(state["record"]), None, response=state.pop("pending_quota"))
            state["count"] += 1
            ctx = task.get()
            write(dict(type="http_attempt", ts=now(), task_id=ctx["id"] if ctx else None, call_id=state["call_id"], provider=state["provider"], attempt=state["count"], phase="request"))
    except Exception:
        count_error()


def http_response(response):
    try:
        state = attempt.get()
        if state is not None:
            ctx = task.get()
            write(dict(type="http_attempt", ts=now(), task_id=ctx["id"] if ctx else None, call_id=state["call_id"], provider=state["provider"], attempt=state["count"], phase="response", http_status=response.status_code))
            if response.status_code == 429:
                state["pending_quota"] = response
    except Exception:
        pass


def quota_event(record, error, response=None):
    try:
        if record.get('_quota_logged'):
            return
        record['_quota_logged'] = True
        path = Path(os.environ.get('JARVIS_METRICS_PATH', str(metrics_path)))
        today = datetime.now().astimezone().date()
        daily = 1
        if path.exists():
            for line in path.read_text(encoding='utf-8').splitlines():
                try:
                    item = json.loads(line)
                    timestamp = datetime.fromisoformat(item.get('ts', '')).astimezone().date()
                    if item.get('type') == 'llm_call' and item.get('provider') == record['provider'] and timestamp == today:
                        daily += 1
                except (ValueError, TypeError, KeyError):
                    continue
        response = response or getattr(error, 'response', None)
        body = getattr(error, 'body', None) or getattr(error, 'details', None)
        if body is None and response is not None and getattr(response, 'is_stream_consumed', False):
            try:
                body = response.json()
            except Exception:
                body = None
        headers = getattr(response, 'headers', {}) or {}
        fields = {}
        def collect(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    compact = key.replace('_', '').replace('-', '').lower()
                    if compact in {'quotametric', 'quotaid', 'retryafter'}:
                        fields.setdefault(compact, redact(item))
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)
        collect(body)
        text = (json.dumps(body, default=str) if body is not None else '') + ' ' + str(error or '')
        source = classify_limit_source(text)
        write(dict(type='quota_event', limit_source=source, ts=now(), task_id=record['task_id'], call_id=record['call_id'], provider=record['provider'], purpose=record['purpose'], calls_so_far_in_task=record['calls_so_far_in_task'], calls_in_last_60s=record['calls_in_last_60s'], tokens_in_last_60s=record['tokens_in_last_60s'], daily_calls_so_far=daily, retry_after=headers.get('retry-after') or fields.get('retryafter'), quota_metric=fields.get('quotametric'), quota_id=fields.get('quotaid'), quota_details=redact(json.dumps(body, default=str)) if body is not None else None, error_message=redact(error) if error else None))
    except Exception:
        count_error()


def _load_recent_calls(provider, monotonic_now):
    """Seed a process-local window from completed calls in the shared log."""
    recent = deque()
    try:
        path = Path(os.environ.get('JARVIS_METRICS_PATH', str(metrics_path)))
        if path.exists():
            now_wall = datetime.now(timezone.utc)
            for line in path.read_text(encoding='utf-8').splitlines():
                try:
                    item = json.loads(line)
                    if item.get('type') != 'llm_call' or item.get('provider') != provider:
                        continue
                    age = (now_wall - datetime.fromisoformat(item['ts'])).total_seconds()
                    if 0 <= age < 60:
                        recent.append([monotonic_now - age, item.get('total_tokens') or 0])
                except (KeyError, TypeError, ValueError):
                    continue
        return deque(sorted(recent, key=lambda entry: entry[0]))
    except Exception:
        count_error()
        return recent


def classify_limit_source(body):
    text = str(body).lower()
    if 'upstream_provider_shared_pool' in text:
        return 'upstream_shared'
    if re.search(r'(?:your|project|api key|apikey).{0,100}(?:quota|rate.limit|exceed|limit)|(?:quota|rate.limit).{0,100}(?:your|project|api key)', text):
        return 'own_quota'
    return 'unknown'


def tool_outcome(tools, fallback_outcome):
    if fallback_outcome == 'cancelled' or not tools:
        return fallback_outcome
    failures = sum(not item['success'] for item in tools)
    return 'failed' if failures == len(tools) else 'partial' if failures else 'success'
