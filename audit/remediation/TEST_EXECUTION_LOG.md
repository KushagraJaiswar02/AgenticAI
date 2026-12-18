# Test execution log

## Baseline and environment

Windows, Python **3.13.5**, Chromium binaries already installed and Playwright **1.63.0**. Baseline pytest **8.4.2**. Branch `overnight/tasks-3-to-7`, clean at entry. The starting revision `e0a4d47` differs from `0dd6562` only by the original eight audit documents. Baseline executed the tracked files from a temporary Git archive through the existing interpreter. Provider credentials and real account data were excluded from the baseline and fixture runs.

Baseline command with `JARVIS_TEST_REAL_BROWSER=1` and `JARVIS_TEST_PUBLIC_SEARCH=0`.

```powershell
python -m pytest -p no:cacheprovider -q -ra --tb=short
```

**977 passed, 13 failed, 3 skipped, 215.43 s.** Failures were eleven launch helper assertion mismatches, the one-turn browser response mismatch and the intermittent browser redirect-followed-by-explicit-navigation case. Skips were two public search tests and one live SMTC case. The earlier audit recorded 919 passing offline regressions and 57 Chromium fixture passes.

## Build and dependency evidence

A temporary virtual environment was created through `python -m venv`. The unmodified requirements initially rejected pytest 9 because the old constraint was `<9`. The updated manifest resolved when the prior exact versions of unrelated dependencies were supplied as constraints. pip **25.1.1 → 26.3**, certifi **2026.7.22 → 2026.11.20**, pyasn1 **0.6.4 → 0.6.5** and pytest **8.4.2 → 9.2.0**. Python and Playwright were unchanged. `python -m pip check` returned `No broken requirements found`. `https://api.osv.dev/v1/querybatch` checked the patched Python versions and returned zero matches across 54 distributions; the original scan reported four affected packages. The resolver did not change the user's existing virtual environment.

```text
annotated-types==0.8.0
anyio==4.15.1
certifi==2026.11.20
cffi==2.1.1
charset-normalizer==3.5.1
colorama==0.4.6
cryptography==50.0.1
distro==1.9.0
google-auth==2.58.0
google-auth-oauthlib==1.5.0
google-genai==1.75.0
greenlet==3.5.6
h11==0.16.0
httpcore==1.0.9
httpx==0.28.1
idna==3.20
iniconfig==2.3.0
jaraco.classes==3.4.0
jaraco.context==6.1.2
jaraco.functools==4.6.0
jiter==0.17.0
keyring==25.7.0
more-itertools==11.2.1
oauthlib==4.0.1
openai==1.109.1
packaging==26.3
pip==26.3
playwright==1.63.0
pluggy==1.6.0
pyasn1==0.6.5
pyasn1_modules==0.4.2
pycparser==3.0
pydantic==2.13.5
pydantic_core==2.46.5
pyee==13.0.1
Pygments==2.21.0
pytest==9.2.0
python-dotenv==1.2.3
pywin32-ctypes==0.2.3
requests==2.34.2
requests-oauthlib==2.0.0
sniffio==1.3.1
SQLAlchemy==2.0.54
tenacity==9.1.4
tqdm==4.70.1
typing_extensions==4.16.0
typing-inspection==0.4.4
urllib3==2.8.0
websockets==16.1.1
winrt-runtime==4.1.0
winrt-Windows.Foundation==4!10.0.28000.2957
winrt-Windows.Foundation.Collections==4!10.0.28000.2957
winrt-Windows.Media.Control==4!10.0.28000.2957
winrt-Windows.Storage.Streams==4!10.0.28000.2957
```

## Regressions after changes

- Filesystem/security and early authority changes exposed tests expecting ordinary delete approval or raw diagnostic fields, plus a mixed YouTube fixture that needed direct workflow handling separated from generic file continuation. After updating contracts and preserving the direct workflow, the offline suite passed **919**, skipped **1**, deselected **73**, 28.23 s.
- Browser run after the first repairs passed 68, failed one and skipped two public checks. The remaining policy test expected an exception to escape `Orchestrator.process`, which intentionally renders the denial. The revised case asserts the denial text, single model call, audit denial, unchanged `about:blank` and no HTTP requests.
- Browser-only with public opt-in passed **71**, 192.16 s. The redirect recovery, policy and multi-step launch/nav tests separately passed **3** in 12.90 s. The prior intermittent redirect case passed in these runs. The browser navigation guard's design was preserved and no definitive root cause for the historical intermittent failure was established.
- Early scenario runs exposed a three-read per-tool cap, ambiguous demonstratives in file matching, search scope misparsing, and an output-name punctuation bug. The changes were verified by repeating the exact prompts. C still lacks content-wide scanning. A still lacks a verified save workflow.
- Targeted adapter/orchestrator run passed **129** in 5.43 s. Included `test_agent_reliability.py`, `test_cloud_providers.py`, `test_gemini.py`, `test_ollama_provider.py`, `test_orchestrator_integration.py`, `test_orchestrator_validation_retry.py`, `test_provider_recovery.py` and `test_openrouter_pinning.py`.
- First combined real Chromium/public run passed **1,025**, skipped **2**, 226.04 s. The additional browser canary/deletion regression passed **1**, 4.82 s. The browser content reached the scripted provider, the fixture remained intact, and the canary was absent from stdout, stderr, audit and JSONL.
- Final combined run passed **1,026**, skipped **2**, failed **0**, 202.63 s. Skips were live SMTC opt-in and unavailable Windows file-symlink privileges. Both public browser smoke tests and the page canary/deletion case ran.

For the combined post-remediation run in the patched environment, the command was:

```powershell
$env:JARVIS_TEST_REAL_BROWSER = '1'
$env:JARVIS_TEST_PUBLIC_SEARCH = '1'
python -m pytest -p no:cacheprovider -q -ra --tb=short
```

`tests/test_remediation_scenarios.py` runs A–M. Optional `JARVIS_SCENARIO_EVIDENCE` records synthetic CLI/tool traces to the specified JSONL file. [Scenario report](REAL_WORLD_SCENARIO_RESULTS.md)

## Independent environment checks

- A Windows directory junction pointing to a configured protected directory rejected read, listing and creation. A separate file-symlink test remained skipped for host privileges.
- A direct subprocess launch with strict networking enabled returned 2988 for the Unicode currency prompt and refused the YouTube auth command with exit code 1. The first PowerShell pipe launch lost the rupee character. UTF-8 pipe encoding and Python I/O encoding were then set explicitly and the assertion passed.

## Live and fixture boundaries

- **Public browser:** G navigated DuckDuckGo and the official Playwright Python browser-context page. Both returned 200 in the independently traced CLI run. The official page supplied text containing local storage, session storage and cookies. The provider and source selection were scripted. [Playwright Isolation](https://playwright.dev/python/docs/browser-contexts)
- **Live usable Ollama:** in a temporary workspace with dotenv disabled, `JARVIS_OFFLINE_MODE=true`, model roles explicitly set to `llama3.2:3b` and a 55 s request timeout, the production CLI passed “Reply with the single word READY.” in 35.12 s and “Use the calculator tool to calculate 7 * 9.” in 2.56 s. The second turn logged the same provider/model on step 0 and step 1 and one successful calculator action between them. Final output was `The result of 7 * 9 is 63.`
- **Live provider limitations:** an earlier production CLI run using the default `qwen3:4b` tool route timed out at 35 s for both prompts. A direct text-only `llama3.2:1b` request timed out under its configured limit. A direct `llama3.2:3b` tool call and continuation succeeded. The true localhost outage test separately verified fallback and safe reporting. These runs do not establish reliable latency across models.
- **Cloud and hardware:** Gemini, Groq and OpenRouter were tested with deterministic fixtures. The live smoke used the existing local Ollama model and avoided submitting any requests using the user's cloud keys. No authenticated YouTube action or real SMTC session was used.
