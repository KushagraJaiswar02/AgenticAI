# Known issues

- **Playlist URL gate:** The `watch?v=...&list=...` form is implemented but its queue behavior in the YouTube app window is unverified. Manual command: `& "C:\Program Files\Google\Chrome\Application\chrome.exe" --app="https://www.youtube.com/watch?v=M7lc1UVf-VE&list=PLFsQleAWXsj_4yDeebiIADdH5FMayBiJo"`.
- Agent-initiated desktop launching was blocked by automatic approval review; see `REPORT.md` for manual commands. The user separately verified Chrome app-window channel and video URLs.
- Native tool selection depends on the provider. A deliberately incorrect browser tool proposal cannot be prevented by tool descriptions alone; guaranteeing that outcome would require routing or authorization changes outside this task.
- The grant and research-scope reports are not yet reproduced end to end. The separate `codex/grant-bug-repro` branch records the available evidence and tests; the original CDP events and denied tool arguments are missing.
- YouTube playlist listings cache up to ten API pages per channel and display ten items per page. When the cap is reached, the reported match count covers the cached pages only; further matches may exist. The 15-second request deadline and attempt budget can stop retrieval earlier.
- Groq and OpenRouter with blank model IDs are skipped by provider construction; if fallback is disabled this can leave no provider. Cerebras is retired and not supported. Gemini's constructor handling is separate. Check model names and fallback settings in `.env`.
- A mocked normal no-tool Ollama request made one `/api/chat` call; model switching may also send an unload request, and a missing model may trigger a fallback retry. A real server trace was not collected.
- The full-registry test demonstrates both a successful YouTube tool selection and the fact that an intentionally incorrect provider can select a browser tool. Full malformed-response and failure-combination coverage remains incomplete; see `REPORT.md`.

- Handle-first lookup and candidate selection have mocked coverage; the handle lookup was also checked live. The real Gemini ambiguity-to-selection flow has not yet been verified after the change. An earlier validation failure cannot be reconstructed because the old logs omitted field names.
- After a non-browser tool runs, provider continuation generally cannot fail over to a different provider; the YouTube tool result is now displayed if the owner fails. Browser evidence has a separate text-only recovery path.

- A malformed Gemini textual function call is rejected rather than displayed. The current provider-failure path does not safely retry it as a native tool call; the user may need to repeat the request.
- Non-browser tool continuations remain pinned to their original provider even after a recoverable daily-quota error; failover remains report-only.

- The cause of the reported Groq 400 is unconfirmed: the original provider error details and request shape were not available in this workspace. New 400 diagnostics log request structure, not message text or tool arguments.

- Observed provider responses include a daily-quota 429 with a retry delay, a rate-limit 429 without a retry delay, and a Groq 400 after failover. These are observations, not fixed free-tier quotas; provider behavior and availability can change.
- Native tool continuations are pinned to their owning provider. General mid-turn cross-provider restart remains unimplemented because replay must preserve tool results without repeating side effects.
- Request counters record provider adapter calls and the explicit Ollama model fallback, not transparent retries inside external SDKs.
- Chromium regression is currently blocked by `test_research_blocks_intermediate_redirect_and_recovers`: the later explicit navigation returned `failed` in the full suite and a single isolated diagnostic run. The root cause is unconfirmed; browser files were not modified. See REPORT.md.
