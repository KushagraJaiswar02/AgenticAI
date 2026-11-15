# Overnight tasks

**Done:** Tasks 3, 4, 5, 6, 7, and 8 (Phase A), each in its own commit. **Blocked:** none. **Skipped:** live checks and live model selection by instruction; Phase B was out of scope.

**Decision waiting:** Browser result pages, Task 7 options (a), (b), or (c). No authorization policy changed.

**Found, not fixed:** The GTA run's underlying media-capture exception was not recorded, so the historical warning cannot establish the cause of that run by itself. Audit logging has no fixed sink filename, so an externally redirected stream named like an ordinary file cannot be recognized by the filename deny-list. The known origin-grant issue remains out of scope.

**Live handoff:** See [LIVE_TEST_SCRIPT.md](LIVE_TEST_SCRIPT.md). Nothing was verified live during this run.

Branch: `overnight/tasks-3-to-7`. Baseline `ecd18fc` records the existing work through Task 2a, which was uncommitted at the start of this run. Baseline suite: 886 passed, 74 skipped. Task 2a is unit-tested, not run live.

## Task 3

Discovery numbers its results, binds a typed collection in the reference store, then stores a pending choice consumed by `_continue_discovery`. One call site needs the same binding: successful local `youtube_search` in `_run_youtube_request`. Provider-selected `youtube_search` is blocked and does not produce a separate result path.

- Status: done. Confirmed separate search rendering and type-blind pronoun substitution. Search uses discovery's choice binder and selection handler. Directory references use recent directories. Compound cancellation clears the pending choice.
- Files: app/orchestrator.py, app/session.py, app/path_resolver.py, app/filesystem_context.py, tests/test_overnight_context.py, tests/test_youtube_conversation.py.
- Tests: three search choice forms, empty list, compound cancel, and create-then-list. Updated an enum-validation fixture to avoid the new intentional empty-choice guard.
- Suite: 892 passed, 74 skipped. Unit-tested, not run live (YouTube results and playback, real-provider pronoun selection).

## Task 4

- Status: done. Confirmed that free-form playback selected the first candidate without checking relevance. The request now uses isolated discovery labeling with the original wording. A missing or negative match offers the closest candidate for an explicit yes. Confirmed playback now says Launched and playing.
- This necessarily changes the inputs and displayed line in Task 2a's playback path. The separate tool-free remainder check still follows a completed model-selected playback.
- System design playlists: the mixed query appends tutorial. Playlist eligibility requires a valid playlist ID and integer itemCount; the orchestrator also removes non-playlists for playlist-only requests. The labeler runs after eligibility and only decorates items, so it cannot cause the empty list. Without the original API payload, no playlist returned versus missing/malformed enrichment remains unverified. Thresholds are unchanged. Empty and filtered-empty results are not reused.
- Files: app/orchestrator.py, app/youtube/discover.py, app/youtube/tools.py, app/youtube_api.py, tests/test_youtube_conversation.py, tests/test_overnight_relevance.py.
- Tests: fake relevance match and no-match with explicit approval, search query and labels, empty response and all-filtered response. The song test now expects isolated relevance and remainder calls, with no second tool-enabled call.
- Suite: 896 passed, 74 skipped. Unit-tested, not run live (real-provider relevance, real YouTube results and playback).

## Task 5

- Status: done. Confirmed missing list default, overwriting model directory args with the user-message tail, and a second workspace-only check after allowed-roots validation. List defaults to cwd; change validates the resolved directory before moving and sends invalid paths back to the model for a bounded retry. Duplicate changes report the first result. Both tools enforce the allowlist and give a plain outside-area reply.
- Reads and writes reject protected names before normal confirmation or file access, including canonical targets. The app sends audit records to logging rather than a fixed file; audit-like filenames and the repository metrics/debug log names are covered. An externally redirected audit stream under an arbitrary benign filename cannot be identified by filename alone.
- The byte count already came from the tool result and used the on-disk size after the write. Added a multiline reply assertion without altering the Windows newline behavior.
- Files: app/filesystem_security.py, app/filesystem_context.py, app/path_resolver.py, app/filesystem_tools.py, app/session.py, app/orchestrator.py and filesystem/orchestrator regression tests.
- Tests: cwd default, shared roots and plain refusals, compound directory retry then read, duplicate navigation summary, protected names and multiline size.
- Suite: 907 passed, 74 skipped. Unit-tested, not run live (CLI and real-provider retry).

## Task 6

- Status: done. Confirmed nested asyncio.run constructs an unawaited _capture coroutine when called from a running loop. The regression reproduced the warning before the fix. Both synchronous verification paths now share capture_sessions, which runs capture on a worker only when the caller owns an active loop.
- The warning can explain Media session unavailable for that call, but the GTA run has no captured underlying exception or event-loop context. That specific attribution remains a hypothesis, and other availability failures are possible.
- Files: app/media_session.py, tests/test_media_session.py. Test: fake async capture called from inside a running loop, checks successful capture and no unawaited warning.
- Suite: 908 passed, 74 skipped. Unit-tested, not run live (Windows media sessions and the GTA run).

## Task 7

- Status: done. Confirmed that the orchestrator used a generic reply after the research scope guard. It now names the action and records only the proposed tool type and parsed target host (or null). Authorization rules were not changed. The historical attempted action cannot be recovered from the redacted evidence.
- Inline scope after a page observation allows get_page_content, get_current_page and open_url. open_url must match an exact URL in the per-turn set: user-provided URLs or eligible links exposed by continued page observations. Normal observed-page links are bounded, query-free and same-origin. A new search after observations is outside this inline scope. The separate autonomous research runner can navigate from a verified Google or DuckDuckGo result page to extracted public result links: it unwraps supported redirects, excludes query-bearing result URLs, and queues candidates from the top-ranked result origin. This is a separate path, not a general host allowlist. Browser URL/public-address checks and document-navigation grants still apply.
- Options awaiting a decision: (a) admit verified result URLs to inline navigation only under a narrow allowlist and existing checks; reuses the browser but widens the destinations a turn can reach, (b) add a separate headless HTTP reader; can avoid browser state but needs separate DNS, redirect, response and extraction controls, and may miss rendered content, (c) leave the scope unchanged; smallest policy surface, with some inline result pages remaining unread.
- Files: app/orchestrator.py, tests/test_overnight_browser_scope.py, tests/test_browser_end_to_end.py.
- Tests: denied navigation and web search report action and host only and do not execute.
- Suite: 910 passed, 74 skipped. Unit-tested, not run live (controlled Brave and real search pages).

## Task 8 — Phase A

- Before editing: every Ollama request uses the same num_ctx from OLLAMA_CONTEXT_WINDOW (default 4096), including general llama3.2:3b, coding qwen3:4b, tool qwen3:4b by default, vision gemma3:4b, and text fallback. Actual overrides were not read.
- The repository does not document the Gemini or Groq per-minute token limits for the active tiers. Look up the effective model and project's tier in the Gemini quota dashboard and the effective Groq model and organization's limits dashboard, including input/output TPM accounting and any per-model sharing.
- Offline baseline before Phase A: 32 schemas, 4,702 estimated tokens (the original Step 0 baseline was 4,718 before the list_directory schema changed). Fixed short examples: chat-only 4,795; single-tool follow-up 4,822; filesystem plus browser follow-up 4,884 estimated prompt tokens.
- Status: done. Shortened tool and parameter descriptions and removed model-facing defaults. Runtime schemas retain their constraints, enums and actual defaults. The entire catalog still travels with ordinary requests.
- After Phase A: 32 schemas, 3,021 estimated tokens, a reduction of 1,681 (35.8%). Same examples: chat-only 3,114; single-tool follow-up 3,141; filesystem plus browser follow-up 3,203. These are controlled prompt estimates, not provider-reported totals or a live distribution.
- Files: app/browser_tools.py, app/filesystem_tools.py, app/tools.py, app/youtube/media_tools.py, app/youtube/tools.py, app/youtube_tools.py, tests/test_browser.py, tests/test_overnight_prompt_catalog.py, and the live handoff.
- Tests: all eight supplied prompts with scripted selections and a test separating schema defaults from runtime defaults. The browser description test checks that search still points to get_page_content for reading results.
- Suite: 919 passed, 74 skipped. Unit-tested, not run live. Model tool selection not verified.
