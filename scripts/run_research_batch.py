"""Run a sequential research workload; each invocation has a unique metrics label."""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = [
    'Research three AI companies, visit their websites, compare their products, save a report.',
    'Research three electric vehicle makers, visit their websites, compare their vehicles, save a report.',
    'Research three cloud storage providers, visit their websites, compare their products, save a report.',
    'Research two Python web frameworks and compare their official documentation.',
    'Research three renewable energy sources and compare their advantages and limitations.',
    'Research recent guidance on password managers using official sources.',
    'Research two space agencies and compare their current missions.',
    'Research three open source databases and compare their documentation.',
    'Research one public museum and summarize its visitor information.',
    'Research something interesting.',
    'Research the best one.',
    'Research https://nonexistent.invalid/ and explain its published pricing.',
]


def preflight():
    try:
        sys.path.insert(0, str(ROOT))
        from app.config import load_settings
        if not load_settings().gemini_api_key:
            return "Gemini API key is not configured"
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            browser.close()
    except Exception as exc:
        return f"Playwright Chromium preflight failed: {type(exc).__name__}: {exc}"
    return None


def should_stop_for_quota(event, stop_on_any_quota=False):
    return event.get('type') == 'quota_event' and (stop_on_any_quota or event.get('provider', '').lower() == 'gemini')


def all_providers_failed(records):
    calls = [item for item in records if item.get('type') == 'llm_call']
    return bool(calls) and all(item.get('status') not in ('ok', 'cache_hit') for item in calls)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pause', type=float, default=5)
    parser.add_argument('--label', help='Metrics label for this batch')
    parser.add_argument('--stop-on-any-quota', action='store_true')
    args = parser.parse_args()
    if args.pause < 0:
        parser.error('--pause must be nonnegative')
    failure = preflight()
    if failure:
        print(f'Preflight failed: {failure}. No tasks were run.', file=sys.stderr)
        return 2
    label = args.label or 'research-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    print(f'Batch label: {label}', flush=True)
    env = os.environ.copy(); env['JARVIS_METRICS_LABEL'] = label; env['PYTHONUTF8'] = '1'
    path = Path(env.get('JARVIS_METRICS_PATH', str(ROOT / 'logs' / 'jarvis_metrics.jsonl')))
    for index, prompt in enumerate(PROMPTS):
        offset = path.stat().st_size if path.exists() else 0
        process = subprocess.Popen([sys.executable, str(ROOT / 'scripts' / 'run_prompt.py'), prompt], cwd=ROOT, env=env)
        found = []; pending = b''; quota = None
        while process.poll() is None:
            if path.exists():
                with path.open('rb') as f:
                    f.seek(offset); chunk = f.read(); offset = f.tell()
                pending += chunk
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    try: item = json.loads(line)
                    except ValueError: continue
                    if item.get('run_label') == label:
                        found.append(item)
                        if should_stop_for_quota(item, args.stop_on_any_quota): quota = item
            # Finish the current task so its fallback and task records are complete;
            # the stop rule is applied before starting the next task.
            time.sleep(.1)
        if path.exists():
            with path.open('rb') as f:
                f.seek(offset); pending += f.read()
            for line in pending.splitlines():
                try: item = json.loads(line)
                except ValueError: continue
                if item.get('run_label') == label: found.append(item)
        quotas = [x for x in found if x.get('type') == 'quota_event']
        task = next((x for x in reversed(found) if x.get('type') == 'task'), None)
        if task:
            print(f"task_id={task['task_id']} llm_calls={task['llm_call_count']} tokens={task['total_tokens']} duration_ms={task['total_duration_ms']} outcome={task['outcome']}", flush=True)
        else:
            print('Task summary unavailable; subprocess exit code:', process.returncode, flush=True)
        if quotas:
            print('Quota event: ' + json.dumps(quotas[-1]), flush=True)
            if any(should_stop_for_quota(event, args.stop_on_any_quota) for event in quotas): return 1
        if all_providers_failed(found):
            print('Batch stopped: all providers failed during this task.', flush=True)
            return 1
        if index + 1 < len(PROMPTS): time.sleep(args.pause)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
