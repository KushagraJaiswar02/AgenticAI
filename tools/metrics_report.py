"""Summarize JARVIS JSONL metrics."""
import argparse
import json
import os
import statistics
from datetime import datetime
from collections import Counter, defaultdict
from pathlib import Path


# Placeholder thresholds for a diagnostic heuristic, not optimization rules.
VERDICT_THRESHOLDS = {'min_research_tasks': 8, 'calls_per_task_median': 4,
                      'prompt_completion_ratio': 10, 'hidden_gap': 5,
                      'failure_share': 0.25}


def verdict(tasks, calls, records, daily, dashboard, baseline=None):
    print('\nVerdict inputs:')
    research = [t for t in tasks if (t.get('task_kind') == 'research' or str(t.get('user_request', '')).strip().lower().startswith('research')) and t.get('tool_call_count', 0) > 0]
    counts = [t.get('llm_call_count', 0) for t in research]
    median_calls = statistics.median(counts) if counts else None
    print(f'  Research tasks with tools: {len(research)}; calls per task median={median_calls}, max={max(counts) if counts else "n/a"}')
    total_tokens = sum(c.get('total_tokens') or 0 for c in calls)
    for name in sorted({c.get('purpose', 'other') for c in calls}):
        group = [c for c in calls if c.get('purpose', 'other') == name]
        print(f'  {name}: call share={len(group)/len(calls):.1%}, token share={(sum(c.get("total_tokens") or 0 for c in group)/total_tokens if total_tokens else 0):.1%}')
    measured = [c for c in calls if c.get('token_source') == 'provider']
    prompts = [c['prompt_tokens'] for c in measured if isinstance(c.get('prompt_tokens'), (int, float))]
    completions = [c['completion_tokens'] for c in measured if isinstance(c.get('completion_tokens'), (int, float))]
    mp = statistics.median(prompts) if prompts else None
    mc = statistics.median(completions) if completions else None
    ratio = mp / mc if mp is not None and mc else None
    print(f'  Provider token counts: median prompt={mp}, median completion={mc}, ratio={round(ratio, 2) if ratio is not None else "n/a"}, smallest prompt={min(prompts) if prompts else "n/a"}')
    gemini_calls = [c for c in calls if c.get('provider') == 'gemini']
    reference = len(gemini_calls) if baseline is not None else daily
    dashboard_value = dashboard - baseline if dashboard is not None and baseline is not None else dashboard
    gap = dashboard_value - reference if dashboard_value is not None else None
    print(f'  Gemini calls logged today: {daily}, dashboard: {dashboard if dashboard is not None else "not supplied"}')
    if gap is not None:
        label = 'selected tasks vs dashboard increase' if baseline is not None else 'today'
        print(f'  Reconciliation ({label}): logged={reference}, dashboard={dashboard_value}, gap={gap}')
        if gap > 0: print('  Positive gap may reflect hidden SDK retries or another consumer of the key; scope and timing can also differ.')
    else: print('  Reconciliation: unverified; dashboard count not supplied')
    event_sources = {x.get('call_id'): x.get('limit_source') or ('upstream_shared' if 'upstream_provider_shared_pool' in str(x.get('quota_details', '')).lower() else 'unknown') for x in records if x.get('type') == 'quota_event'}
    failures = Counter((c.get('provider'), c.get('status'), event_sources.get(c.get('call_id'), 'unknown') if c.get('status') == 'rate_limited' else '') for c in calls if c.get('status') in ('timeout', 'rate_limited', 'quota_exhausted', 'error'))
    print('  Failure mix:', dict(failures) if failures else 'none')
    print('Leading suspect (heuristic, not a conclusion):', end=' ')
    t = VERDICT_THRESHOLDS
    if len(research) < t['min_research_tasks']:
        print(f"insufficient data ({len(research)} < {t['min_research_tasks']} research tasks with tools)")
    elif gap is not None and gap >= t['hidden_gap']:
        print(f"hidden calls; dashboard gap {gap} >= {t['hidden_gap']}")
    elif calls and sum(v for (provider, status, source), v in failures.items() if status == 'timeout' or (status == 'rate_limited' and source == 'upstream_shared')) / len(calls) >= t['failure_share']:
        print(f"provider availability; timeout and shared-pool failures reach {t['failure_share']:.0%} of calls")
    elif median_calls is not None and median_calls >= t['calls_per_task_median']:
        print(f"many calls per task; median {median_calls} >= {t['calls_per_task_median']}")
    elif ratio is not None and ratio >= t['prompt_completion_ratio']:
        print(f"prompt overhead; median prompt/completion ratio {ratio:.1f} >= {t['prompt_completion_ratio']}")
    else:
        print('no threshold met; collect more evidence')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--last', type=int)
    parser.add_argument('--task')
    parser.add_argument('--label', default='live')
    parser.add_argument('--dashboard-count', type=int)
    parser.add_argument('--dashboard-baseline', type=int)
    args = parser.parse_args()
    if args.dashboard_baseline is not None and args.dashboard_count is None:
        parser.error('--dashboard-baseline requires --dashboard-count')
    path = Path(os.environ.get('JARVIS_METRICS_PATH', str(Path(__file__).resolve().parents[1] / 'logs' / 'jarvis_metrics.jsonl')))
    records = []
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
    today = datetime.now().astimezone().date()
    daily = sum(1 for x in records if x.get('type') == 'llm_call' and x.get('provider') == 'gemini' and x.get('ts') and datetime.fromisoformat(x['ts']).astimezone().date() == today and x.get('run_label', 'live') != 'test')
    print(f'Gemini calls logged today: {daily}')
    records = [x for x in records if x.get('run_label', 'live') == args.label]
    tasks = [x for x in records if x.get('type') == 'task']
    if args.task:
        tasks = [x for x in tasks if x.get('task_id') == args.task]
    if args.last is not None:
        tasks = tasks[-max(0, args.last):] if args.last > 0 else []
    ids = {x['task_id'] for x in tasks}
    calls = [x for x in records if x.get('type') == 'llm_call' and (x.get('task_id') in ids or (not args.task and args.last is None and args.label != 'live'))]
    print('Per task:')
    for t in tasks:
        print(f"  {t['task_id']} calls={t['llm_call_count']} tokens={t['total_tokens']} duration_ms={t['total_duration_ms']} outcome={t['outcome']}")
        for c in sorted((x for x in records if x.get('type') == 'llm_call' and x.get('task_id') == t['task_id']), key=lambda x: x.get('ts', '')):
            print(f"    {c['purpose']} {c['provider']} tokens={c.get('total_tokens')} latency_ms={c.get('latency_ms')} status={c['status']}")
    print('\nPer provider:')
    for provider in sorted({x['provider'] for x in calls}):
        group = [x for x in calls if x['provider'] == provider]
        failures = sum(x['status'] != 'ok' for x in group)
        print(f"  {provider}: calls={len(group)} tokens={sum(x.get('total_tokens') or 0 for x in group)} avg_latency_ms={sum(x['latency_ms'] for x in group)/len(group):.1f} failure_rate={failures/len(group):.1%} 429={sum(x.get('http_status') == 429 for x in group)}")
    print('\nPer purpose:')
    for name in sorted({x['purpose'] for x in calls}):
        group = [x for x in calls if x['purpose'] == name]
        print(f"  {name}: calls={len(group)} tokens={sum(x.get('total_tokens') or 0 for x in group)}")
    print('\nAverage estimated prompt breakdown:')
    for key in ('system_prompt', 'history', 'tool_schemas', 'user_input', 'tool_results'):
        print(f"  {key}: {sum(x['prompt_breakdown_tokens'][key] for x in calls)/len(calls):.1f}" if calls else f'  {key}: n/a')
    comparable = [x for x in calls if x['token_source'] == 'provider']
    print('Average provider prompt minus estimated breakdown:', round(sum(x['prompt_tokens'] - sum(x['prompt_breakdown_tokens'].values()) for x in comparable)/len(comparable), 1) if comparable else 'n/a')
    hashes = Counter(x['prompt_hash'] for x in calls)
    print('\nRedundant calls:', sum(bool(x.get('possible_redundant_call')) for x in calls))
    print('Top repeated prompt hashes:', hashes.most_common(5))
    print('Calls per task:', dict(sorted(Counter(t['llm_call_count'] for t in tasks).items())))
    print('Most expensive tasks:')
    for t in sorted(tasks, key=lambda x: x['total_tokens'], reverse=True)[:5]:
        print(f"  {t['task_id']} {t['total_tokens']} tokens")
    print('Quota events:')
    for x in records:
        if x.get('type') == 'quota_event' and (x.get('task_id') in ids or (not args.task and args.last is None)):
            print(f"  {x['ts']} {x['provider']} calls_last_60s={x.get('calls_in_last_60s')} daily_calls={x.get('daily_calls_so_far')}")
    verdict(tasks, calls, records, daily, args.dashboard_count, args.dashboard_baseline)


if __name__ == '__main__':
    main()
