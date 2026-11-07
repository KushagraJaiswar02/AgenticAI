"""Construct request diagnostics without recording message or tool argument content."""

def schema_shape(schema):
    """Retain only the structural parts of a tool parameter schema."""
    if not isinstance(schema, dict):
        return {}
    shape = {}
    if isinstance(schema.get('type'), str):
        shape['type'] = schema['type']
    if isinstance(schema.get('properties'), dict):
        shape['properties'] = {name: schema_shape(value) for name, value in schema['properties'].items()}
    if isinstance(schema.get('required'), list):
        shape['required'] = [name for name in schema['required'] if isinstance(name, str)]
    if isinstance(schema.get('items'), dict):
        shape['items'] = schema_shape(schema['items'])
    if isinstance(schema.get('anyOf'), list):
        shape['anyOf'] = [schema_shape(item) for item in schema['anyOf']]
    if isinstance(schema.get('enum'), list):
        shape['enum_count'] = len(schema['enum'])
    return shape


def chat_shape(messages, tools):
    roles = []
    call_count = result_count = matched = 0
    pending = set()
    for item in messages:
        role = item.get('role', 'unknown')
        roles.append(role if role in {'system', 'user', 'assistant', 'tool'} else 'unknown')
        calls = item.get('tool_calls') or []
        call_count += len(calls)
        pending.update(call.get('id') for call in calls if isinstance(call, dict) and call.get('id'))
        if role == 'tool':
            result_count += 1
            identifier = item.get('tool_call_id')
            if identifier in pending:
                matched += 1
                pending.discard(identifier)
    schemas = []
    for tool in tools or []:
        function = tool.get('function') or {}
        schema = function.get('parameters') or {}
        schemas.append({'name': function.get('name'), 'parameters': schema_shape(schema)})
    return {'roles': roles, 'message_count': len(roles), 'tool_calls': call_count,
            'tool_results': result_count, 'matched_tool_results': matched, 'unmatched_tool_results': result_count - matched, 'unanswered_tool_calls': len(pending), 'tools': schemas, 'source': 'actual chat request'}


def gemini_shape(contents, tools):
    roles, calls, results, matched = [], 0, 0, 0
    pending = []
    if isinstance(contents, str):
        contents = [type("TextMessage", (), {"role": "user", "parts": ()})()]
    for item in contents:
        role = getattr(item, 'role', None)
        roles.append(role if role in {'user', 'model', 'system'} else 'unknown')
        for part in getattr(item, 'parts', None) or []:
            call = getattr(part, 'function_call', None)
            result = getattr(part, 'function_response', None)
            if call is not None:
                calls += 1
                pending.append(getattr(call, 'id', None) or getattr(call, 'name', None))
            if result is not None:
                results += 1
                key = getattr(result, 'id', None) or getattr(result, 'name', None)
                if key is not None and key in pending:
                    pending.remove(key)
                    matched += 1
    schemas = [{'name': tool.name, 'parameters': schema_shape(tool.parameters)} for tool in tools or []]
    return {'roles': roles, 'message_count': len(roles), 'tool_calls': calls, 'tool_results': results,
            'matched_tool_results': matched, 'unmatched_tool_results': results - matched,
            'unanswered_tool_calls': len(pending), 'tools': schemas, 'source': 'actual Gemini contents'}
