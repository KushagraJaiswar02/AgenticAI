"""Deterministic limits for tool data sent to models or stored in history."""

import json

from app.browser_security import BROWSER_TOOL_NAMES

MAX_TOOL_RESULT_CHARS = 6000
READ_FILE_CHUNK_CHARS = 2400


def compact_tool_result(tool_name: str, result: dict) -> dict:
    """Return a bounded JSON-serializable result without mutating the tool output."""
    data = dict(result)
    if isinstance(data.get('result'), dict):
        data = _shape(tool_name, data)
        data['result'] = _shape(tool_name, data['result'])
    else:
        data = _shape(tool_name, data)
    serialized = json.dumps(data, ensure_ascii=True, sort_keys=True, default=str)
    if tool_name == 'read_file' and len(serialized) > MAX_TOOL_RESULT_CHARS:
        original = result.get('result') if isinstance(result.get('result'), dict) else result
        content = original.get('content')
        target = data.get('result') if isinstance(data.get('result'), dict) else data
        if isinstance(content, str):
            chunk = min(READ_FILE_CHUNK_CHARS, len(content) // 2)
            while chunk > 0 and len(serialized) > MAX_TOOL_RESULT_CHARS:
                chunk = int(chunk * 0.8)
                target['content'] = content[:chunk] + f'\n[{len(content) - 2 * chunk} chars omitted]\n' + (content[-chunk:] if chunk else '')
                if target is not data and isinstance(data.get('content'), str):
                    data['content'] = target['content']
                serialized = json.dumps(data, ensure_ascii=True, sort_keys=True, default=str)
    if len(serialized) <= MAX_TOOL_RESULT_CHARS:
        return data
    # Keep the result valid JSON even when arbitrary fields or escaped text are large.
    prefix = serialized[:MAX_TOOL_RESULT_CHARS]
    while True:
        omitted = len(serialized) - len(prefix)
        bounded = {'content': prefix + f'[truncated, {omitted} more chars]'}
        if len(json.dumps(bounded, ensure_ascii=True, sort_keys=True)) <= MAX_TOOL_RESULT_CHARS:
            return bounded
        prefix = prefix[:-100]


def _shape(tool_name: str, value: dict) -> dict:
    data = dict(value)
    if tool_name == 'read_file' and isinstance(data.get('content'), str):
        content = data['content']
        if len(content) > READ_FILE_CHUNK_CHARS * 2:
            omitted = len(content) - READ_FILE_CHUNK_CHARS * 2
            data['content'] = (content[:READ_FILE_CHUNK_CHARS] + f'\n[{omitted} chars omitted]\n'
                               + content[-READ_FILE_CHUNK_CHARS:])
    if tool_name == 'list_directory' and isinstance(data.get('entries'), list):
        data['total_count'] = len(data['entries'])
        data['entries'] = data['entries'][:50]
    if tool_name in BROWSER_TOOL_NAMES:
        if isinstance(data.get('content'), str):
            content = data['content']
            snippets = [part.strip()[:500] for part in content.split('\n\n') if part.strip()][:3]
            data['content'] = '\n\n'.join(snippets)
            if len(data['content']) < len(content):
                data['truncated'] = True
                if isinstance(data.get('matches'), list):
                    data['matches'] = [{**item, 'truncated': True} if isinstance(item, dict) else item for item in data['matches']]
        if isinstance(data.get('prior_observations'), list):
            data['prior_observations'] = [_shape(tool_name, item) for item in data['prior_observations'] if isinstance(item, dict)][:3]
    return data
