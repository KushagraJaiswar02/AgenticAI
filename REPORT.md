# Unattended work report

## Phase 1 — YouTube branch (in progress)

The previous default run skipped real-browser tests because `JARVIS_TEST_REAL_BROWSER` was unset. Two public-search tests have a separate opt-in. Chromium-enabled runs were started on main in a separate worktree and on this branch.

Audit against main: `session.py` adds a separate YouTube state field and extends YouTube history redaction; existing browser context and redaction logic are unchanged. `orchestrator.py` increments its turn, applies the existing YouTube request budget around tool continuations, and exposes new-tool errors in results. No browser authorization or grant logic is changed. `audit.py` adds YouTube tool names to existing argument redaction. `youtube_api.py` only adds an import and per-attempt estimated quota logging; no requests or security behavior change.

Conservative decision: a fake provider that deliberately proposes `search_web` or `open_browser` cannot simultaneously be guaranteed to call `youtube_open_channel` under native provider routing, absent a new router or changed browser authorization. Those alternatives are explicitly prohibited. The negative test must instead verify tool availability/descriptions and record the model's actual choice, not substitute a fabricated routing guarantee.

## BLOCKED

- The earlier automatic approval review rejected process launch; do not retry or work around it. Manual launcher checks:
  ```powershell
  & "C:\Program Files\Google\Chrome\Application\chrome.exe" --app="https://www.youtube.com/@YouTube"
  & "C:\Program Files\Google\Chrome\Application\chrome.exe" --app="https://www.youtube.com/watch?v=M7lc1UVf-VE"
  & "C:\Program Files\Google\Chrome\Application\chrome.exe" --app="https://www.youtube.com/watch?v=M7lc1UVf-VE&list=PLFsQleAWXsj_4yDeebiIADdH5FMayBiJo"
  ```
- Playlist queue behavior is unverified.

Phase 1 progress: playlist listings now show ten at a time, retain a bounded buffer and continuation token, and replace the visible index list on each page. `scripts/run_prompt.py` is provided but was not run because a real prompt may launch a process. Automatic Brave fallback was removed: the locked decision that Brave is used only when explicitly requested is the conservative resolution of the conflicting fallback text. Focused tests: 15 passed. Full Chromium-enabled runs are still in progress.
