"""Measure provider-reported Gemini prompt overhead with three generation calls."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from google import genai
from google.genai import types

from app import metrics
from app.browser_research import PLAN_INSTRUCTION
from app.config import load_settings
from tools.prompt_overhead import schemas


def main():
    settings = load_settings()
    if not settings.gemini_api_key:
        print('Gemini API key is not configured.', file=sys.stderr)
        return 1
    os.environ['JARVIS_METRICS_LABEL'] = 'overhead'
    client = genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(
        timeout=int(settings.gemini_timeout * 1000), retry_options=types.HttpRetryOptions(attempts=1)))
    declarations = schemas(settings)
    prompt = 'hello'
    print('System instruction: JARVIS research planner; schemas: normal Gemini tool definitions.')
    print('This combined configuration is a controlled comparison; the research planner normally sends no tools.')
    results = {}
    for name, has_system, has_tools in [('A', True, True), ('B', True, False), ('C', False, False)]:
        config = types.GenerateContentConfig(
            temperature=0, max_output_tokens=1,
            system_instruction=PLAN_INSTRUCTION if has_system else None,
            tools=[types.Tool(function_declarations=declarations)] if has_tools else None,
        )
        payload = {'contents': prompt, 'system_instruction': PLAN_INSTRUCTION if has_system else None,
                   'tools': declarations if has_tools else None}
        try:
            response = metrics.invoke('gemini', settings.gemini_model, payload,
                lambda: client.models.generate_content(model=settings.gemini_model, contents=prompt, config=config),
                max_retries=0, timeout=settings.gemini_timeout)
            usage = getattr(response, 'usage_metadata', None)
            tokens = getattr(usage, 'prompt_token_count', None)
            results[name] = tokens if isinstance(tokens, int) else None
            metrics.write({'type': 'overhead_measurement', 'ts': metrics.now(), 'scenario': name,
                           'provider': 'gemini', 'model': settings.gemini_model,
                           'prompt_tokens': results[name], 'token_source': 'provider' if results[name] is not None else 'unverified'})
            print(f"{name}: {results[name] if results[name] is not None else 'unverified (provider usage missing)'}")
        except Exception as exc:
            results[name] = None
            metrics.write({'type': 'overhead_measurement', 'ts': metrics.now(), 'scenario': name,
                           'provider': 'gemini', 'model': settings.gemini_model,
                           'prompt_tokens': None, 'token_source': 'unverified', 'error_type': type(exc).__name__})
            print(f'{name}: unverified ({type(exc).__name__})')
    for label, first, second in [('tool_schemas', 'A', 'B'), ('system_prompt', 'B', 'C')]:
        value = results[first] - results[second] if results[first] is not None and results[second] is not None else None
        print(f'{label} = {first} - {second}: {value if value is not None else "unverified"}')
    print('Differences are marginal token counts for this exact configuration; additive behavior in other requests is unverified.')
    return 0 if all(value is not None for value in results.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
