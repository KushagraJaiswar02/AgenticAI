# Automatic entity registration — Phase 2 report

Implementation date: 2026-11-09. This report concerns the reviewed unified-context registration phase; the existing ledger and Phase 1 correctness gate are unchanged.

## Architecture and hook

`ConversationState` owns the Phase 1 index. `Orchestrator.process` sets a `ContextVar` for the active state for the duration of a turn and resets it in `finally`; independent turns using a shared registry do not bind the registry permanently to a conversation. `ToolRegistry._execute_instrumented` invokes the centralized post-execution adapter after tool input validation, policy/confirmation checks, execution and result normalization. It also covers nested registry calls. Calls made without an active conversation do not register entities.

The contract in `app/entity_registration.py` receives state, tool name, normalized arguments already validated by the tool call, structured `ToolExecutionResult`, execution status, request ID, timestamp, and tool where required. Arguments are used only for a privacy/stability check, never as the source of an entity ID. Only a completed successful call and known result shape are considered. Each individual candidate must meet domain-specific ID, label, status, URL and path checks. A successful list can register individually evidenced items without claiming that the list is complete. No LLM or other tool is called by registration.

Registration is bounded to 25 search videos/results or ten playlists per outcome. A registration/index failure is caught and logged with tool name and exception type only, without entity metadata or exception text; it cannot change the completed tool result. Capacity remains the Phase 1 reject-when-full policy, with no eviction of valid entities.

## Supported outcomes

| Tool | Registration |
|---|---|
| `youtube_search` | Valid returned video IDs/titles from an `available` structured result, with whitelisted channel metadata. |
| `youtube_channel_latest_video` | Valid video ID/title and available duration, timestamp, counts and channel identifiers when present. |
| `youtube_open_channel` | Valid returned channel ID/title, excluding candidate lists. |
| `youtube_list_playlists` | Valid playlist IDs/titles from the explicitly returned list. |
| `youtube_inspect` | Video metadata only when `available` evidence and metadata contain the same valid ID. This can update an existing video. |
| `open_url` | Successfully navigated public HTTP(S) result URL/title, when the requested URL has no query or fragment. |
| `search_web` | Explicit structured `sources` entries only, each with a validated public URL; their one-based source order is kept as `result_rank`. |
| `create_file`, `create_directory`, `read_file`, `list_directory` | Resolved existing file/folder path from the successful result, independently checked against that tool's existing filesystem boundary; directory entries themselves are not inferred from names. |

`youtube_video_details` currently returns no video ID in its structured result; SMTC titles and title-only matches cannot safely establish an API entity here, so it is unsupported. Playback launches do not prove a page/video opened or played, so `youtube_play` is unsupported. `copy_file`, `move_file`, `rename_file`, `write_file`, `delete_file`, and `search_files` are not registered in this phase; their output shapes and lifecycle implications need separate adapter design. Browser page-content text is not a result list. A non-research search may return no structured sources. Missing IDs, failed/blocked outcomes, raw text, invalid URLs and unauthorized paths produce no entities. URLs containing queries/fragments are excluded to avoid storing sensitive values or fabricating a query-free destination. Browser results currently redact their output URLs; a redirect that adds a query is not exposed to this adapter, so exact final-query identity remains unverified. Entity registration never grants navigation or filesystem permission.

## Identity, updates and lifetime

`EntityIndex.upsert` matches conversation owner, domain, entity type and exact external ID. An update preserves the internal entity ID, first provenance, created time and original fixed expiry; it merges bounded metadata, updates the label and recency, and validates the result before replacing it. Separate external IDs remain separate. Existing manually registered duplicate identities, if any, are not silently deleted; the most recent matching entity is updated. Original Phase 1 `register` semantics remain unchanged.

The default capacity stays 50 and the default TTL stays one hour; an update cannot extend it. Expired entries are excluded, and a new observation after expiry creates a new reference. Conversation-specific indexes and context-local routing prevent ordinary turns from updating another conversation. In-memory entity references are cleared on conversation close and are not restart-persistent.

## Files and verification

New: `app/entity_registration.py`, `tests/test_entity_registration.py`, this report. Modified: `app/entity_context.py`, `app/tools.py`, `app/orchestrator.py`. Existing Phase 1 changes remain in the workspace. No browser grant, filesystem boundary, YouTube playback, policy, confirmation or pending-choice logic was changed.

Targeted registration, entity, clarification, filesystem, browser, YouTube and safety tests: **314 passed, 2 skipped in 8.12 seconds**. Both skips were real desktop-browser tests without the real-browser flag. A subsequent focused registration and index run passed 40 tests after contradictory outcome checks were added. One initial targeted invocation named nonexistent test files and ran no tests; the corrected invocation produced the result above.

Full regression with `JARVIS_TEST_REAL_BROWSER=1` is recorded below after completion.

## Phase 3 prerequisites

A future phase must define and test deterministic reference resolution, disambiguation, explicit-name precedence, stale-target handling and the trust boundary between a remembered ID and an authorized operation. This phase deliberately does not consume registered entities for tool execution or implement pronoun resolution. A safe browser result-set identity/order abstraction and metadata/video-ID exposure require further review before building those workflows.

Full real-browser-enabled run: **735 passed, 0 failed, 0 pytest errors, 3 skipped in 163.44 seconds**. Two public-search tests require `JARVIS_TEST_PUBLIC_SEARCH=1`; one live SMTC test requires `JARVIS_TEST_LIVE_SMTC=1`. Chromium/Brave fixture tests completed. The process printed `JARVIS metrics errors: 10`; prior instrumentation traced these to deliberate metrics failure-injection tests.

The first full run completed with **734 passed, 1 failed, 3 skipped in 167.18 seconds**: `test_research_blocks_intermediate_redirect_and_recovers` failed on the later explicit navigation. That test calls `BrowserContext` directly, outside the registration hook, and the same intermittent regression was already documented in `KNOWN_ISSUES.md`. An isolated rerun passed; its root cause remains unconfirmed. No browser behavior or safety test was changed.
