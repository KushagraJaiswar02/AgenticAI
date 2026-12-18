# JARVIS quota investigation

## What was measured and how to rerun it

The research batch labelled `research-20261108-212947` ran 12 sequential tasks. The report combines task and provider-call records from `logs/jarvis_metrics.jsonl`; its per-purpose token breakdown includes provider-reported counts where available. The dashboard comparison used the AI Studio request count before and after the batch. The prompt-component breakdown is estimated.

From PowerShell in the JARVIS directory, activate the project environment, check Playwright, record the AI Studio count, and run the batch. Replace both example zeroes with the actual dashboard readings:

```powershell
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\Activate.ps1
python -c "import playwright; print(playwright.__file__)"
$before = 0 # AI Studio count before the batch
$batch = "research-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
python scripts/run_research_batch.py --label $batch
$after = 0 # AI Studio count after the batch
python tools/metrics_report.py --label $batch --dashboard-baseline $before --dashboard-count $after
python tools/prompt_overhead.py
```

The runner checks the Gemini key and launches headless Chromium before beginning. The overhead command makes a token-count API request; its quota impact is unverified.

## Results

In the measured batch, the AI Studio count rose from 21 to 42: **21 dashboard requests and 21 logged Gemini calls**, a gap of zero for that interval. This is a batch comparison, not a claim that daily total usage was 21. Tasks made a median of 2 LLM calls and a maximum of 4. Of 25 logged LLM calls, 12 were planners and 13 summarizers. Summarizers accounted for 84.5% of the recorded tokens. Token totals on failed calls may be unavailable.

The batch had two Gemini timeouts and two OpenRouter 429 responses classified as upstream shared-pool limits. Two Groq fallback calls succeeded. This is a small sample. Consider moving Groq ahead of the free OpenRouter route in `LLM_PROVIDER_ORDER`; the existing default remains unchanged. The order is controlled by that setting, and `LLM_PROVIDER` no longer reorders the chain. When fallback is disabled, the first configured provider is used.

The following table is a separate snapshot of records labelled `live` only, excluding separately labelled research batches and tests. Percentiles use the nearest-rank method and successful calls only. The current Gemini timeout setting was 30 seconds; older live records did not retain their configured timeout. The live-labelled records contained zero Gemini timeouts.

| Provider | Successful calls | p50 ms | p95 ms | Maximum ms |
| --- | ---: | ---: | ---: | ---: |
| Gemini | 16 | 1187.55 | 1531.83 | 1531.83 |
| Groq | 0 | unavailable | unavailable | unavailable |
| OpenRouter | 0 | unavailable | unavailable | unavailable |
| Ollama | 0 | unavailable | unavailable | unavailable |

The prompt-overhead script produced this output:

```text
Bare hello: 2
Default Gemini system instruction: 0 (JARVIS sends none on a normal request)
Research planner system instruction alone: unverified (ValueError: system_instruction parameter is not supported in Gemini API.)
Tool schemas alone: unverified (ValueError: tools parameter is not supported in Gemini API.)
Research planner request including its instruction: unverified (ValueError: system_instruction parameter is not supported in Gemini API.)
count_tokens quota impact: unverified for this project.
```

## What is not established

- Whether the full plan, browse, and synthesize flow was exercised across the intended scenarios: several tasks failed or stopped early during browser navigation.
- The cause of the Gemini 504 responses. The recorded response is a deadline error; whether Google or an intermediary imposed it is unverified.
- Whether all Gemini SDK-internal retries are visible in the existing measurements. The observed batch dashboard gap was zero, which does not establish visibility for every scenario.
- The cause of the approximately 210-request day around November 5–6. Instrumentation was not running for that period, so the cause is unverified.

## Known TODOs

- Gemini prompt-component breakdown needs verification against the actual serialized provider request.
- Task outcome accuracy needs further work where tools succeed but the resulting research is incomplete or not useful. The current outcome is based on tool-call results and does not judge answer quality.

## Decisions

Metrics logging remains enabled by default. Verdict thresholds are placeholders and were not tuned to these results. They produce a heuristic, not a conclusion. `JARVIS_MAX_LLM_ATTEMPTS_PER_TASK` defaults to 20 as a placeholder; reaching it prevents further task LLM attempts and returns a limit message. The Gemini timeout was not changed.
