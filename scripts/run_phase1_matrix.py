"""Run at most ten independent YouTube requests, sequentially, with a pause."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = (
    'Open the @BeastBoyShub YouTube channel in Brave.',
    'Open the @NASA YouTube channel in Brave.',
    'Open the @mkbhd YouTube channel in Brave.',
    'Inspect YouTube https://www.youtube.com/watch?v=jNQXAC9IVRw',
    'Inspect YouTube https://www.youtube.com/watch?v=9bZkp7q19f0',
    'Search YouTube for NASA Artemis mission updates.',
    'Find Python beginner tutorials on YouTube.',
    'Open that YouTube channel.',
    'Open the @jarvis-nonexistent-channel-973640159284 YouTube channel in Brave.',
    'Could you take me to the YouTube page for @Kurzgesagt using Brave?',
)
MAX_TASKS = 10


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pause', type=float, default=5.0)
    args = parser.parse_args()
    if not 0 < args.pause <= 300:
        parser.error('--pause must be greater than zero and at most 300 seconds')
    if len(PROMPTS) != MAX_TASKS:
        parser.error('matrix must contain exactly ten tasks')
    label = 'phase1-matrix-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    env = os.environ.copy()
    env.update(JARVIS_METRICS_LABEL=label, PYTHONUTF8='1')
    path = Path(env.get('JARVIS_METRICS_PATH', str(ROOT / 'logs' / 'jarvis_metrics.jsonl')))
    output = ROOT / 'logs' / (label + '.json')
    rows = []
    print('Run label:', label, flush=True)
    for index, prompt in enumerate(PROMPTS[:MAX_TASKS], 1):
        offset = path.stat().st_size if path.exists() else 0
        print(f'Running {index}/{MAX_TASKS}: {prompt}', flush=True)
        process = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'run_prompt.py'), prompt],
                                 cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
        records = []
        if path.exists():
            with path.open('r', encoding='utf-8') as stream:
                stream.seek(offset)
                for line in stream:
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if record.get('run_label') == label:
                        records.append(record)
        task = next((item for item in reversed(records) if item.get('type') == 'task'), None)
        task_id = task.get('task_id') if task else None
        calls = [item for item in records if item.get('type') == 'tool_call' and item.get('task_id') == task_id]
        estimates = [int(x) for x in re.findall(r'YouTube API \S+ estimated quota units: (\d+)', process.stdout + '\n' + process.stderr)]
        row = {'number': index, 'request': prompt, 'task_id': task_id,
               'tools_called': [item['tool_name'] for item in calls],
               'outcome': task.get('outcome') if task else 'unverified',
               'llm_calls': task.get('llm_call_count') if task else None,
               'response_chars': task.get('response_chars') if task else None,
               'quota_units_estimate': sum(estimates) if estimates else None,
               'failed_tools': [{'tool': item['tool_name'], 'status': item.get('result_status'), 'error_type': item.get('error_type')} for item in calls if not item.get('success')],
               'exit_code': process.returncode}
        rows.append(row)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({'label': label, 'tasks': rows}, indent=2, ensure_ascii=False), encoding='utf-8')
        print('Result:', json.dumps(row, ensure_ascii=False), flush=True)
        print('Quota units:', f'{sum(estimates)} (logged estimate)' if estimates else 'unverified (not logged)', flush=True)
        if index < MAX_TASKS:
            time.sleep(args.pause)
    print('Results file:', output, flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
