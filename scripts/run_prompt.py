"""Run one prompt or a multi-turn text script and print audited tool events."""
import argparse
import sys
from pathlib import Path
from unittest.mock import patch

# Support both python scripts/run_prompt.py and python -m scripts.run_prompt.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main as entry
from app.audit import AuditLogger


def run_script(prompts):
    calls = [[] for _ in prompts]
    original = AuditLogger.record
    factory = entry.create_llm_provider
    managers = []
    current = -1
    def create_provider(settings):
        provider = factory(settings)
        managers.append(provider)
        return provider
    def record(self, **item):
        if 0 <= current < len(calls) and item.get('tool_name'):
            calls[current].append(item['tool_name'])
        return original(self, **item)
    def read():
        nonlocal current
        current += 1
        return prompts[current] if current < len(prompts) else 'exit'
    with patch.object(entry, 'read_input', side_effect=read), patch.object(AuditLogger, 'record', record), patch.object(entry, 'create_llm_provider', side_effect=create_provider):
        status = entry.main()
    for index, (prompt, events) in enumerate(zip(prompts, calls), 1):
        print(f'Turn {index}: {prompt}')
        print('Tool events: ' + (', '.join(events) if events else '(none)'))
    counts = managers[0].request_counts() if managers and hasattr(managers[0], "request_counts") else {}
    print("LLM requests by provider: " + (", ".join(f"{name}={count}" for name, count in counts.items()) if counts else "none"))
    return status


def run(prompt):
    return run_script([prompt])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run a prompt or a UTF-8 file with one prompt per line. May launch applications.')
    parser.add_argument('prompt', nargs='?')
    parser.add_argument('--script', type=Path, help='UTF-8 file containing one prompt per line')
    args = parser.parse_args()
    if bool(args.prompt) == bool(args.script):
        parser.error('provide either one prompt or --script FILE')
    lines = [line.strip() for line in args.script.read_text(encoding='utf-8-sig').splitlines() if line.strip() and not line.lstrip().startswith('#')] if args.script else [args.prompt]
    if not lines:
        parser.error('script has no prompts')
    raise SystemExit(run_script(lines))
