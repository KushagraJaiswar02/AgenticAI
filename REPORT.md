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

## Audited changes against main

The following is the requested diff for the four integration files:

```diff
diff --git a/app/audit.py b/app/audit.py
index a4fdc88..44f889c 100644
--- a/app/audit.py
+++ b/app/audit.py
@@ -10,13 +10,15 @@ from typing import Any
 from app.browser_security import BROWSER_TOOL_NAMES
 from app.youtube_identity import YOUTUBE_TOOLS

+YOUTUBE_AUDIT_TOOLS = YOUTUBE_TOOLS | {"youtube_open_channel", "youtube_channel_latest_video", "youtube_list_playlists", "youtube_play"}
+
 class AuditLogger:
     def __init__(self, logger: logging.Logger | None = None) -> None:
         self._logger = logger or logging.getLogger("jarvis.audit")
         self.records: list[dict[str, Any]] = []

     def record(self, **record: Any) -> None:
-        if record.get("tool_name") in BROWSER_TOOL_NAMES | YOUTUBE_TOOLS and "arguments" in record:
+        if record.get("tool_name") in BROWSER_TOOL_NAMES | YOUTUBE_AUDIT_TOOLS and "arguments" in record:
             record["arguments"] = "[REDACTED]"
         safe = {key: self._sanitize(value, key) for key, value in record.items()}
         safe.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
diff --git a/app/orchestrator.py b/app/orchestrator.py
index dd5dbcf..3416d92 100644
--- a/app/orchestrator.py
+++ b/app/orchestrator.py
@@ -95,6 +95,7 @@ class Orchestrator:
             active_browser_request.reset(token)

     def _process(self, user_message: str, *, images: list[str] | None = None) -> str:
+        self._state.youtube.turn += 1
         normalized = normalize_input(user_message)
         if not normalized:
             raise ApplicationError("Message must not be empty")
@@ -141,9 +142,10 @@ class Orchestrator:
             if response.tool_call is None:
                 return self._record_response(normalized, response.text)

-            response = self._continue_tool_calls(
-                response, normalized, request_id, images=images, conversation=conversation, events=events,
-            )
+            with youtube_request_budget():
+                response = self._continue_tool_calls(
+                    response, normalized, request_id, images=images, conversation=conversation, events=events,
+                )
             self._state.record_turn(normalized, response, tool_events=events)
             return response
         except ApplicationError:
@@ -768,6 +770,8 @@ class Orchestrator:
     @staticmethod
     def _tool_result_payload(tool_result: ToolExecutionResult) -> dict:
         payload = dict(tool_result.data or {})
+        if tool_result.tool_name in {"youtube_open_channel", "youtube_channel_latest_video", "youtube_list_playlists", "youtube_play"} and not tool_result.success:
+            payload.update({"success": False, "error": tool_result.error})
         if tool_result.tool_name not in {
             "create_file", "read_file", "write_file", "list_directory", "change_directory",
             "search_files", "create_directory", "copy_file", "move_file", "rename_file", "delete_file",
diff --git a/app/session.py b/app/session.py
index aa3a5d5..e5bba1a 100644
--- a/app/session.py
+++ b/app/session.py
@@ -15,6 +15,9 @@ from app.browser_security import BROWSER_TOOL_NAMES
 from app.llm import ConversationMessage, ToolCall
 from app.path_resolver import PathResolver
 from app.youtube_identity import YOUTUBE_TOOLS
+from app.youtube.state import YouTubeState
+
+YOUTUBE_SESSION_TOOLS = YOUTUBE_TOOLS | {"youtube_open_channel", "youtube_channel_latest_video", "youtube_list_playlists", "youtube_play"}


 @dataclass
@@ -28,6 +31,7 @@ class PendingConfirmation:
 class ConversationState:
     filesystem_context: FilesystemContext | None = None
     browser_context: BrowserContext | None = None
+    youtube: YouTubeState = field(default_factory=YouTubeState)
     history: list[tuple[str, str]] = field(default_factory=list)
     message_history: list[ConversationMessage] = field(default_factory=list)
     pending_tool_events: list[ConversationMessage] = field(default_factory=list)
@@ -40,7 +44,7 @@ class ConversationState:
                for event in events if event.content.startswith("TOOL_CALL ")):
             user_message = "[Browser request omitted from history]"
             assistant_message = "[Browser response omitted from history]"
-        if any(event.content.split(" ", 2)[1] in YOUTUBE_TOOLS
+        if any(event.content.split(" ", 2)[1] in YOUTUBE_SESSION_TOOLS
                for event in events if event.content.startswith("TOOL_CALL ")):
             user_message = "[YouTube request omitted from history]"
             assistant_message = "[YouTube response omitted from history]"
@@ -55,13 +59,13 @@ class ConversationState:

     def record_tool_call(self, tool_name: str, arguments: dict[str, Any], *, events: list[ConversationMessage] | None = None) -> None:
         target = self.pending_tool_events if events is None else events
-        if tool_name in BROWSER_TOOL_NAMES | YOUTUBE_TOOLS:
+        if tool_name in BROWSER_TOOL_NAMES | YOUTUBE_SESSION_TOOLS:
             arguments = {"redacted": True}
         target.append(ConversationMessage("assistant", f"TOOL_CALL {tool_name} {json.dumps(arguments, sort_keys=True, default=str)}"))

     def record_tool_result(self, tool_name: str, result: dict[str, Any], *, events: list[ConversationMessage] | None = None) -> None:
         target = self.pending_tool_events if events is None else events
-        if tool_name in BROWSER_TOOL_NAMES | YOUTUBE_TOOLS:
+        if tool_name in BROWSER_TOOL_NAMES | YOUTUBE_SESSION_TOOLS:
             data = result.get("result")
             data = data if isinstance(data, dict) else result
             result = {key: data[key] for key in ("status", "http_status") if key in data}
diff --git a/app/youtube_api.py b/app/youtube_api.py
index f4bdc7d..8391ce7 100644
--- a/app/youtube_api.py
+++ b/app/youtube_api.py
@@ -1,6 +1,7 @@
 """Bounded read-only access to the official YouTube Data API."""

 import json
+import logging
 from contextlib import contextmanager
 from contextvars import ContextVar
 from dataclasses import dataclass, field
@@ -163,6 +164,7 @@ class YouTubeAPI:
     def _get(self, client: httpx.Client, endpoint: str, params: dict, schema, budget: _RequestBudget):
         for attempt in range(2):
             remaining = budget.reserve()
+            logging.getLogger("jarvis.youtube").info("YouTube API %s estimated quota units: %s", endpoint, 100 if endpoint == "search" else 1)
             try:
                 with client.stream("GET", endpoint, params=params,
                                    timeout=httpx.Timeout(min(5, remaining), connect=min(3, remaining))) as response:
```

## Final verification and commits

- Chromium-enabled main baseline: **553 passed, 2 skipped** (`JARVIS_TEST_REAL_BROWSER=1`; public-search opt-in remains off).
- Chromium-enabled final YouTube branch: **570 passed, 2 skipped** in 178.84 seconds. The increase is 17 new tests. The intermediate focused suite also passed all 17 YouTube tests. The two temporary failures while adding pagination were explained by old mocks returning the previous service shape and were corrected.
- YouTube branch commits added in this session: `9a3b683`, `d9262e6`, `c7af373`, `a876ada`, `0699bbf`; its original three commits remain `c65dda0`, `d1a4945`, `26869e9`.
- Grant branch: `e2b1036`. Its report and characterization tests are in the separate worktree `C:\PROJECTSPACE\WorkSpace\JARVIS-grant-repro`.
- On both branches, `git diff --stat main -- app/browser_navigation.py app/browser_security.py app/browser_research.py` is empty. `git diff --stat main -- 'app/browser*'` is also empty on both branches.
- Housekeeping checks used mocked providers/HTTP: both blank-model providers were skipped with fallback disabled, and one no-tool Ollama prompt made one mocked `/api/chat` request. No live Ollama trace was obtained.
- The current CLI has no explicit session-reset command; starting a new CLI session constructs fresh YouTube state.

The exact original failure traces remain unavailable. For Bug A, collect the sanitized requested URL and main-frame CDP event details listed in the grant-branch report. For Bug B, collect the denied tool name, sanitized arguments/destination and the tool definitions offered for that continuation. A faithful failing reproduction and a justified fix depend on those details.

## YouTube channel follow-up — 2026-11-08

Handle-first resolution uses `channels.list(forHandle=...)` for a single token or explicit handle. Search is used only when no handle result is found; ambiguous results are enriched in one `channels.list` request and stored as ordered session candidates, with a separate 10-turn expiry. A pending-candidate reminder is added to provider conversation because YouTube history is redacted. The open-channel tool accepts a name/handle, channel ID, or candidate reference, and its description directs channel choices back to this tool.

Validation diagnostics now record the tool name, schema field (unknown fields are labeled `<other>`), and a safe validation message without argument values. The exact cause of the reported earlier validation failure cannot be determined: old logs omitted field names and arguments. Previously `handle_or_name` was required, extra fields were forbidden, and `target` accepted only `app` or `brave`; additionally, `ToolRegistry.definitions()` (`app/tools.py:154-170`) strips enum/union details from provider-facing schemas. A differently named or missing parameter or invalid target is plausible, but not established. The revised description and optional alternative fields make the intended forms explicit.

Provider failover investigation: `app/provider_manager.py:59-82` validates an owner-bound, single-use continuation receipt and only permits a later provider when a recovery prompt exists. `app/provider_manager.py:141-148` creates that prompt only for recoverable errors with browser evidence and no images; otherwise it stops. The recovery is text-only and sends neither native tool call nor result (`app/provider_manager.py:99-116`). Gemini stores provider-specific native content/function responses in `app/gemini_provider.py:85-96,135`, with turn ownership on `app/llm.py:29-44`. Therefore a non-browser tool continuation cannot simply be transferred to another provider. The current environment constructed Gemini, OpenRouter, Groq, and Ollama, so a failure listing only Gemini can reflect this continuation restriction rather than absence of the others. This is an investigation, not a provider-manager change.

When a final provider call fails, YouTube candidate lists are rendered locally and other non-browser tool results are shown in sanitized, bounded form. Browser handling remains unchanged. Provider tool selection itself remains model-dependent.

Live verification: a read-only API call resolved `beastboyshub` directly to channel title BeastBoyShub (channel ID `UCI86prlqXhbkREDMTaORvLQ`). No application or browser was launched. The ambiguity-to-ordinal Gemini interaction, launcher, and playlist queue were not verified live; mocked tests cover candidate choices, expiry, quota, validation logging, and result preservation. The first focused run failed because its existing mock did not yet include the newly required channel-details request; the mock was updated to check both quota costs.

Local commits: `0f38ae1` and `58049ca`. No provider-manager, browser navigation, browser security, or browser research files changed.

Chromium-enabled regression after this follow-up: **577 passed, 2 skipped** in 194.38 seconds, compared with the previous 570 passed, 2 skipped. The seven additional passing cases cover handle lookup and search fallback, three candidate references, expiry/ID selection, result preservation/context, and safe schema logging. The skipped public-search cases remain separately opt-in. `git diff --stat main -- app/browser_navigation.py app/browser_security.py app/browser_research.py` is empty.

## YouTube follow-up #2 — 2026-11-08

Playback now uses `kind`, `ref`, and optional `open_in`; channel opening uses the same `open_in` enum. Descriptions direct the model to request Brave only when the user explicitly asks. The descriptions are guidance to a native tool-calling model, not a deterministic guarantee against a model choosing Brave. The schema-retry payload includes each failing field, allowed values or expected type, and received type without the received value.

Playlist name search filters a per-channel cache by case-insensitive title tokens. Fetching the cache makes at most ten `playlists.list` calls, with shared attempt accounting and the existing 15-second deadline. It reports whether the API page cap was reached, returns at most ten matching items, and preserves the displayed ordering for later references. `next_page` retains the current query. Changing channel clears the cache. The normal shared YouTube budget is six attempts; for playlist retrieval it is extended to allow up to ten additional attempts, including retries, under the same deadline. Calls are logged with their quota cost.

A per-turn per-tool guard returns feedback on the fourth attempted call. The launcher records one sanitized INFO event per attempt, giving tool, destination, URL kind, and outcome; it does not log URLs, IDs, or argv. Launch success wording follows only a successful `Popen` return. Launches were mocked in tests; no real process launch was attempted.

### Gemini textual call leak

`app/gemini_provider.py:184-198` previously recognized only `TOOL_CALL <simple_name> <JSON>`. The observed `default_api:youtube_play` prefix did not match, so it was treated as ordinary text and could reach `app/orchestrator.py:146`. The adapter now rejects this malformed prefix and the `MALFORMED_FUNCTION_CALL` finish reason. The existing validation-retry mechanism requires a parsed `ToolCall`; it cannot safely reconstruct unquoted malformed arguments. The adapter therefore reports an invalid provider response rather than fabricating a call or exposing the text. Automatic retry of that malformed response remains unimplemented.

### Daily-quota failover investigation (report only)

`app/provider_failures.py:17,79-80,142` treats both daily quota and rate limit as recoverable categories. A fresh request may try the next configured provider. Once a tool call is owned by a provider, however, `app/provider_manager.py:59-82,141-148` requires its native continuation and breaks on a recoverable failure when no browser evidence is present. Gemini continuation uses provider-specific native message/function-response objects (`app/gemini_provider.py:85-96`). Thus the reported failure followed already-executed tools and the continuation ownership rule; it was not because daily quota is globally non-retryable. No provider-manager code was changed.

A possible future **design sketch**, not an applied or complete patch, is to change the continuation failure branch as follows:

```diff
-                    if not browser_evidence or images or failure.category not in RECOVERABLE:
+                    if images or failure.category not in RECOVERABLE:
                         break
-                    recovery_prompt = self._browser_summary_prompt(prompt, browser_evidence)
+                    if browser_evidence:
+                        recovery_prompt = self._browser_summary_prompt(prompt, browser_evidence)
+                    else:
+                        recovery_prompt = make_bounded_untrusted_tool_result_prompt(prompt, tool_result)
```

That sketch also requires a separate non-browser synthesis instruction and wording, privacy review for sending tool results to another provider, and tests. The existing recovery branch must remain text-only with tools disabled; it must not re-execute a completed tool or replay Gemini-native messages to a different adapter. This follow-up instead renders the last tool result in plain language when the provider fails.

Focused mocked tests cover swapped enums, validation messages, malformed textual calls, cache/filter/index behavior, the ten-page quota cap, loop guard, sanitized launch logs and plain-language fallback. No real-provider or real-launch verification was performed in this follow-up. The playlist app-window queue remains unverified.

Local code commits: `c6620ef`, `d5df2e2`, and `6dd249d`. Browser navigation, security, and research files remain unchanged.

Final Chromium-enabled suite after follow-up #2: **585 passed, 2 skipped** in 189.46 seconds. The immediately preceding branch baseline was 577 passed, 2 skipped (the earlier reported 570 was before follow-up #1). The two skipped cases require the separate public-search opt-in. `git diff --stat main -- app/browser_navigation.py app/browser_security.py app/browser_research.py` is empty. The query-continuation fix and old-argument retry guidance are in `6dd249d` and `7aefea4`. The Gemini/launcher and playlist queue behavior has not been rechecked live.

## Follow-up #3 — provider cooldown and routing diagnostics

Provider cooldowns are held in the `ProviderManager` instance. A daily-quota 429 with a retry delay is skipped until that delay expires; a rate-limit 429 without a retry delay is skipped for 60 seconds. An INFO line identifies each skipped provider and UTC deadline. The normal fallback order remains unchanged and cooldowns disappear on restart. Fake-clock tests exercise expiry. A cooldown does not change the existing native-tool continuation ownership rule.

400 responses now record a sanitized request shape: message roles/counts, tool call/result counts and matched/unmatched pairs where the adapter provides them, and tool names and parameter structure. No message bodies, tool arguments, tool IDs, descriptions, keys, or provider error bodies are logged. Chat-completion, Gemini and Ollama adapters attach actual request structure where available; generic providers fall back to an explicitly labeled estimate. Mocked tests exercise the Groq shape and verify private strings are absent.

Groq 400 investigation: the reported historical audit output/error body was not present in the workspace, so the precise 400 cause cannot be established. The code does **not** replay a previous provider's native tool messages as native Groq tool messages on a fresh request: `app/session.py:60-80` records prior tool events as assistant text, and `app/chat_provider.py:47-50` copies only user/assistant text into new chat history. Groq-native continuation uses its own `turn.messages` and matching tool result (`app/chat_provider.py:58-66,99-109`). Provider-manager recovery after a completed tool is restricted to a text-only browser-evidence path (`app/provider_manager.py:86-89,122-133,164-168`). A long markdown table remains text; these facts do not prove whether Groq rejected a schema, context size, or another request detail. The next 400 will include a structural diagnostic without the request content. No live Groq 400 was induced.

Latest-video and playlist tools now resolve explicit names or handles through the read-only service and do not launch; tests patch the launcher and assert it is never called. Each YouTube tool has one short usage example. `tests/data/youtube_phrases` contains 26 phrases, including Hinglish. `scripts/run_prompt.py --script tests/data/youtube_phrases` replays one line per turn in one session and prints per-turn audited tool events. The script was tested with a mocked entry point and was not run against a real provider because it can launch apps.

No browser navigation, security, or research file was changed. Playlist app-window queue behavior and the original Groq 400 remain unverified live.

Final Chromium-enabled suite for follow-up #3: **592 passed, 2 skipped** in 181.77 seconds (previous: 585 passed, 2 skipped). Public-search tests remain separately opt-in. Code commits: `0892431`, `19a1127`, `68323bc`. The three browser navigation/security/research paths have an empty diff against main. No live-provider replay, application launch, or intentional live 400 was performed.

## Quota-efficiency follow-up — 2026-11-08

Provider manager calls now log one request-accounting line containing provider, model, turn ID, and tool-loop step; no prompt content is included. In-memory counters are exposed in `scripts/run_prompt.py` output. Explicit Ollama model fallback attempts are counted separately; transparent SDK-internal retries are not visible to this counter. YouTube open-channel, latest-video, playlist-listing, and play tool results now use deterministic user-facing templates, including errors, avoiding the post-tool model call. Latest-video descriptions are capped at 200 characters and playback wording reports only that a window opened. Focused tests cover each template and model accounting.

Provider-pinned turns: existing native tool continuations retain their provider ownership and single-use receipt (`app/provider_manager.py:65-76`). General restart on a different provider mid-turn is not implemented: it would require neutralizing provider-specific message state, preserving all tool results and permissions, and proving side effects are not executed again. This is a larger change; the existing restricted text-only browser-evidence fallback remains unchanged.

Ollama investigation: the current configured order is Gemini, OpenRouter, Groq, Ollama, with fallback enabled. `app/provider_manager.py:183-186` stops fallback after an invalid-request classification such as HTTP 400. If the reported Groq 400 occurred in the same failed request, that break explains why Ollama was not tried; `app/orchestrator.py:129-140` then tries the deterministic local intent router and logs when no local capability matches. Original detailed provider logs were not present in this workspace, so the exact historical sequence cannot be independently confirmed. A read-only probe of the configured local endpoint succeeded during this follow-up and reported `gemma3:4b`, `llama3.2:1b`, `llama3.2:3b`, and `qwen3:4b`; this does not establish historical reachability. Startup now logs reachability and installed model names without starting or installing Ollama.

`docs/KNOWN_ISSUES.md` records the observed daily-quota 429 with retry delay, a 429 without one, and a Groq 400 after failover without asserting fixed quota amounts. No real-provider tool or application launch was performed in this follow-up. Browser navigation, security, and research files were not modified.

Final Chromium-enabled regression for this follow-up: **594 passed, 1 failed, 2 skipped** in 164.72 seconds. Failure: `tests/test_browser_end_to_end.py::test_research_blocks_intermediate_redirect_and_recovers` expected the second explicit navigation status `navigated`, but got `failed`; the preceding redirect was rejected with `Browser navigation left the approved origin`. One isolated diagnostic run of that test also failed with the same assertion. The cause is unconfirmed; this test calls the browser context directly, and browser navigation/security/research files were not changed. The earlier full run before the final accounting change returned **594 passed, 2 skipped**. No repeated retry loop or browser fix was attempted.

The request-accounting output was checked with a mocked replay entry point; no live replay or application launch was performed. The request counter covers provider adapter calls and explicit Ollama model fallback, but cannot see transparent retries internal to external SDKs. The configured local Ollama endpoint was reachable during the read-only probe; no process was launched or installed.
