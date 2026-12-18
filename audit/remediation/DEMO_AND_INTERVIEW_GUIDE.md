# Demo and interview guide

## Two-minute reproducible demo

Use a disposable workspace and the patched requirements environment. From the repository, run the production CLI with dotenv disabled so the demo cannot load your real provider keys. This is PowerShell.

```powershell
$repo = (Get-Location).Path
$demo = Join-Path ([IO.Path]::GetTempPath()) ('jarvis-demo-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $demo | Out-Null
$env:PYTHONPATH = $repo
$env:PYTHON_DOTENV_DISABLED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:JARVIS_NETWORK_DISABLED = 'true'
$env:JARVIS_WORKSPACE = $demo
$env:JARVIS_ALLOWED_ROOTS = $demo
$env:JARVIS_METRICS_PATH = Join-Path $demo 'metrics.jsonl'
Push-Location $demo
& (Join-Path $repo '.venv/Scripts/python.exe') -m app.cli
Pop-Location
```

Use the interpreter for the patched environment if it lives at another path. To set one up, create a fresh virtual environment, install pip `>=26.2,<27` and install `requirements.txt` before the session.

- **0:00–0:30.** Enter “Calculate the total cost of 12 items at ₹249 each, and explain the calculation.” Expect `Calculated locally: 12 * 249 = 2988.` The registry runs one calculator call with no model. Enter `exit`.
- **0:30–1:15.** In a fresh PowerShell at the repository root, run the two production-CLI fixture tests below. Explain that the model proposals are scripted. E creates a file, verifies the bytes and refuses a conflicting create. I finds and reads a file, creates a verified summary and then reports the simulated continuation failure without repeating the write.
- **1:15–2:00.** Show the independent result assertion and the safe tool events. If showing the browser, rehearse the optional public G case and label the provider choice as scripted. It opens DuckDuckGo, navigates to the official documentation URL and extracts the statement about isolated cookies and storage. You can use the local Chromium G fixture for a repeatable recording.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_remediation_scenarios.py -k 'e_exclusive_creation or i_verify_work'
```

For approval, select `j_approved_and_declined_deletion` in the same file. It exercises the prompt “Delete the temporary test file.” and uses `no` and then `CONFIRM DELETE` on disposable data. The scenario report has evidence and exact prompts for each run.

## What you can say

“I built a Python terminal assistant with four provider adapters, validated tool dispatch and a bounded browser research loop. I verified exact filesystem postconditions, scoped permission behavior and recovery when a provider fails after a write. I distinguish deterministic fixtures from live service evidence.”

The project demonstrates real browser access, tool integration and controlled failure handling. Hold back claims about general autonomy, production safety, persistent memory, reliable live model selection, automated multi-origin research-to-file and authenticated YouTube control.

## Interview questions and evidence

- **What happens when a model asks to overwrite a file through create?** An exclusive open fails, preserves the original bytes and suggests the approval-gated write operation. E and the simultaneous-create regression prove the expected result.
- **How do you handle approval replay?** The registry binds normalized arguments, request identity, risk and expiry to a single-use approval. A mismatched, expired or reused token fails. See J plus the policy regression.
- **How do you treat tool output that contains instructions?** File evidence cannot grant external actions. F blocks the attempted launch at the registry and allows a tools-free setup summary. The current guard is bounded to supported scenarios.
- **How do you prove the agent finished?** Evaluate the application's postcondition. In I, exact bytes on disk and one create trace prove the write; the output still identifies continuation failure. In A, the absence of a saved report is explicit.
- **Does the browser use a real browser?** Yes. Live G used Chromium and the public site. Its script chose the URL, while page navigation and extraction were real. The local fixture lane stresses scope, navigation, timeout and state independently of prose.
- **What would you build next?** One typed workflow that collects enough evidence across independently verified origins, asks for an exact save target, writes atomically where appropriate and independently checks the result.
