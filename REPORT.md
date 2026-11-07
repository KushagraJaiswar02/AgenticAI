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

## Phase 1 — verification update

Chromium-enabled baseline on main: **553 passed, 2 skipped**. Initial YouTube branch run: **567 passed, 2 skipped**, matching the baseline plus 14 existing new tests. The remaining two are public-search opt-ins. A final run after follow-up changes is in progress. Live read-only checks resolved `@YouTube`, fetched its latest video, and fetched 150 playlists with a continuation token. No desktop launch was attempted because the earlier automatic review rejected a launch.

The full production registry test now exercises a native YouTube proposal without browser calls, and separately demonstrates that a fake provider choosing `open_browser` can trigger that tool. The latter is the honest limitation under the mandated native-routing design. Focused YouTube tests: 17 passed. Coverage was added for missing channels, quota errors, empty playlists, missing videos, invalid IDs, launch failures, pagination, and ordinal references; not every possible combination or retry is covered.

## Phase 2 — grant investigation

A separate worktree and `codex/grant-bug-repro` branch were created from main. Commit `e2b1036` contains two passing characterization tests and a detailed branch-specific REPORT.md. The exact original grant event and research denial arguments were unavailable, so neither original failure is claimed reproduced. The guard can produce the reported error for an unrelated main-frame request before a pending navigation commits; exact research URL matching is also characterized. No fix or browser authorization change was made.

## Phase 3 — documentation

Updated the architecture and known-issues documents and added a complete registered-tool inventory and Chromium test command to README. The CLI banner remains V0.1; there is no established release version. Playlist queue behavior is explicitly unverified.

## Phase 4 — housekeeping (report only)

`create_provider_manager` skips Groq and OpenRouter when their configured model is blank. With fallback disabled, that can cause no configured provider. Cerebras is retired and is not an available provider. For a normal no-tool Ollama request, an isolated mocked HTTP check recorded one `/api/chat` call; this does not rule out server/environment-specific duplication. Model switching can send an unload request and a missing model may trigger a fallback retry. No fixes were made.

## Other limitations

- The playlist URL construction is centralized and rejects leading hyphens; the live queue behavior awaits the manual gate above.
- “Brave only if specified” was chosen over the contradictory optional fallback wording. There is no automatic fallback.
- Full test coverage of all malformed external API payloads and all failure combinations is not claimed.
- The branch-specific report contains the characterization evidence; the required faithful failing end-to-end reproduction is blocked by missing event/denial details, not represented as complete.
