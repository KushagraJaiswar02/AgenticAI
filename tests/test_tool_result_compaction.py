import json

from app.tool_result_compaction import MAX_TOOL_RESULT_CHARS, compact_tool_result
from app.session import ConversationState
from app.llm import ConversationMessage


def test_hard_cap_and_marker():
    result = compact_tool_result('other', {'value': 'x' * 20000})
    assert len(json.dumps(result, ensure_ascii=True, sort_keys=True)) <= MAX_TOOL_RESULT_CHARS
    assert '[truncated, ' in result['content']
    assert 'more chars]' in result['content']


def test_read_file_keeps_both_ends():
    result = compact_tool_result('read_file', {'path': 'file', 'content': 'A' * 5000 + 'B' * 5000})
    assert result['content'].startswith('A' * 100)
    assert result['content'].endswith('B' * 100)
    assert '[5200 chars omitted]' in result['content']


def test_read_file_keeps_both_ends_when_json_escaping_expands_content():
    content = 'START' + '\n' * 5000 + 'END'
    result = compact_tool_result('read_file', {'content': content})
    assert result['content'].startswith('START') and result['content'].endswith('END')
    assert len(json.dumps(result, ensure_ascii=True, sort_keys=True)) <= MAX_TOOL_RESULT_CHARS


def test_wrapped_read_result_keeps_path_and_content_within_limit():
    data = {'path': 'requirements.md', 'content': 'start' + 'x' * 15000 + 'end'}
    result = compact_tool_result('read_file', {**data, 'success': True, 'result': data})
    assert result['path'] == result['result']['path'] == 'requirements.md'
    assert result['result']['content'].endswith('end')
    assert len(json.dumps(result, ensure_ascii=True, sort_keys=True)) <= MAX_TOOL_RESULT_CHARS


def test_browser_snippets_and_directory_entries():
    page = compact_tool_result('get_page_content', {'title': 'T', 'url': 'https://example.com', 'content': '\n\n'.join(['a' * 800] * 5)})
    assert page['title'] == 'T' and page['url'] == 'https://example.com'
    assert len(page['content']) == 1504 and page['truncated']
    listing = compact_tool_result('list_directory', {'entries': list(range(80))})
    assert listing['entries'] == list(range(50)) and listing['total_count'] == 80


def test_old_result_stub_keeps_both_events_and_applies_to_legacy_history():
    state = ConversationState()
    events = []
    state.record_tool_call('read_file', {'path': 'requirements.txt'}, events=events, call_id='call-1')
    state.record_tool_result('read_file', {'content': 'secret'}, events=events, call_id='call-1')
    state.record_turn('read', 'done', tool_events=events)
    assert state.message_history[1].content.startswith('TOOL_CALL read_file')
    assert 'read_file(requirements.txt)' in state.message_history[2].content
    assert 'secret' not in state.message_history[2].content
    assert state.message_history[1].call_id == state.message_history[2].call_id == 'call-1'
    state.message_history[2] = ConversationMessage('assistant', 'TOOL_RESULT read_file {"content": "legacy"}')
    assert 'legacy' not in state.recent_messages()[2].content


def test_budget_drops_whole_exchange_including_tool_pair():
    state = ConversationState()
    events = []
    state.record_tool_call('read_file', {'path': 'old'}, events=events)
    state.record_tool_result('read_file', {'content': 'old'}, events=events)
    state.record_turn('old request', 'x' * 24000, tool_events=events)
    state.record_turn('new request', 'new answer')
    assert [message.content for message in state.recent_messages()] == ['new request', 'new answer']


def test_message_limit_drops_whole_exchange():
    state = ConversationState(history_limit=2)
    events = []
    state.record_tool_call('read_file', {'path': 'old'}, events=events)
    state.record_tool_result('read_file', {'content': 'old'}, events=events)
    state.record_turn('old request', 'old answer', tool_events=events)
    state.record_turn('new request', 'new answer')
    assert [message.content for message in state.recent_messages()] == ['new request', 'new answer']
