# YouTube SMTC verification investigation

2026-11-09: The Start Menu YouTube shortcut points to `chrome_proxy.exe` with `--profile-directory=Default --app-id=agimnkijcaahngcdmfeangaknmldooml`. Chrome's Default profile contains a matching `_crx_agimnkijcaahngcdmfeangaknmldooml` application directory. The media-session source observed in the supplied spike and a fresh SMTC read is `Chrome._crx_agimnkijcamfeangaknmldooml`; these identifiers differ.

A launch using the shortcut's argv and `https://www.youtube.com/watch?v=jfKfPfyJRdk` was attempted. Before and twelve seconds after the process started, SMTC exposed the same paused Chrome session with an unrelated title; this did not establish that the observed session belongs to the launched app. The discrepancy is unresolved. The latest-video integration therefore does not supply an app ID and always returns playback unverified. Do not substitute the observed ID until it is independently tied to the installed app.

The WinRT reader was exercised against the live Windows session and returned distinct Brave and Chrome session IDs, titles, playback statuses and timeline values. The user must run the opt-in test with a playing app and independently confirm the session ID. The evaluator's status-only result is weaker than advancing position: Windows can cache timeline values and a matching playing session alone cannot establish that a newly launched URL caused that session.

Live check (PowerShell): close Brave, open the installed YouTube app, play a video, and substitute the independently confirmed SMTC session ID and exact title:

```powershell
$env:JARVIS_TEST_LIVE_SMTC='1'
$env:JARVIS_SMTC_APP_ID='<confirmed SMTC app ID>'
$env:JARVIS_SMTC_TITLE='<exact playing video title>'
.\.venv\Scripts\python.exe -m pytest -q -s tests/test_media_session.py::test_live_smtc
```

The test checks only the ID supplied by the operator; it does not independently prove that ID belongs to the installed app. Keep Phase 1 and its correctness gate pending.

## Regression results

2026-11-09: `JARVIS_TEST_REAL_BROWSER=1 .venv\Scripts\python.exe -m pytest -q -rs` (environment variable set in PowerShell) completed with **653 passed, 0 failed, 0 pytest errors, 3 skipped** in 164.76 seconds. Chromium and Brave fixture tests completed. Two public-search tests were skipped because `JARVIS_TEST_PUBLIC_SEARCH` was not set; one live SMTC test was skipped because `JARVIS_TEST_LIVE_SMTC` was not set. The process also printed `JARVIS metrics errors: 10`; a separate instrumented run traced those increments to tests that deliberately inject metrics failures, rather than pytest setup errors.

## Updated identity and controls (2026-11-09)

The user confirmed through Get-StartApps that `Chrome._crx_agimnkijcamfeangaknmldooml` is the installed YouTube app SMTC ID. A fresh SMTC read returned that exact ID with a paused YouTube session. It is stored separately as `youtube_app.smtc_app_id`; it is not derived from the shortcut launch ID. The installed app ignores a video URL supplied at launch, so launching a specific video remains unresolved.

The live test now takes no ID or title environment variables. Start a video in the installed app, then run:

```powershell
$env:JARVIS_TEST_LIVE_SMTC='1'
.\.venv\Scripts\python.exe -m pytest -q -s tests/test_media_session.py::test_live_smtc
```

It pauses, resumes, seeks, and attempts to restore the original position and playback state. Run it only when changing the current session is acceptable.
