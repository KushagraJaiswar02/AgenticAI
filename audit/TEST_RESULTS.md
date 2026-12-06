# Test results

## Environment and evidence

Run on 6 December 2026, Windows, Python 3.13.5, pytest 8.4.2 and Playwright 1.63.0. A fresh `git archive` of commit `0dd6562` ran from a temporary directory via the existing project interpreter. This excluded the working copy's ignored dotenv, database and logs. Tests wrote disposable artifacts, isolated metrics and local fixture data. No installs or dependency changes. Commands below assume the project interpreter is available.

- **Offline/default regression:** `python -m pytest -p no:cacheprovider -m "not integration" -q -ra --tb=short`, with real-browser and public-search opt-ins off. **919 passed, 1 skipped, 73 deselected in 20.74 s.** The explicit skip was the real Windows SMTC opt-in in `tests/test_media_session.py:68`.
- **Real Chromium fixtures:** `JARVIS_TEST_REAL_BROWSER=1`, public opt-in off, `python -m pytest -p no:cacheprovider tests/test_browser_end_to_end.py -q -ra --tb=short`. **57 passed, 12 failed, 2 skipped in 165.96 s.** Real Chromium, local HTTP fixtures and a scripted model. The public tests were then run separately.
- **Public search regression:** the same browser file with `JARVIS_TEST_PUBLIC_SEARCH=1 -k public_search_smoke -s` (environment switch and pytest selector, respectively). **2 failed, 69 deselected in 8.73 s.** Both aborted in the launch helper before sending the query.
- **Independent production browser-tool smoke:** live Brave and a new ephemeral context via `BrowserContext` and production registry. DuckDuckGo HTTP 200, `get_page_content` provided 1,400 characters with the query-related marker. No live model used.
- **Independent CLI smoke:** `python -m app.cli` with offline provider routing, a deliberately unreachable local Ollama endpoint and one-second configured timeouts. Calculator fallback and provider failure rendering were observed. No cloud calls.
- **Independent workspace smoke:** scripted model plus real orchestrator, registry and temporary filesystem, tested create/readback and file search → read. No live model used.
- **Dependencies:** `pip check` passed. Exact-version OSV check found matches on four packages. [Security audit](SECURITY_AUDIT.md)

**PASS** applies to the layer named in each scenario. **FAIL** means the stated behavior or assertion failed. **BLOCKED** means the complete live scenario could not be established in this run. Cloud requests and authorized YouTube writes would require a separately scoped provider/account check. Those services and real media playback were excluded.

## Requested test matrix

### T01 · Simple conversational question

**PASS, scripted model. BLOCKED, live model.** Run `tests/test_orchestrator_integration.py:26` with supplied text response and no tool. Expected the assistant to render the text without execution. The assertion passed. The separate CLI general question in T09 verified the unavailable-model path only. Source `app/orchestrator.py:189–449`, `app/main.py:114–137`.

### T02 · Multi-step reasoning

**PASS, bounded research mechanics with scripted planning. BLOCKED, live reasoning quality.** Run the local-fixture Chromium research cases for multiple pages and missing topics. Expected objective-dependent source traversal, partial findings and synthesis input from collected evidence. `test_autonomous_three_page_research_survives_provider_failure`, `test_missing_topic_reports_absence_without_requesting_a_summary` and multi-section fixture tests passed in the Chromium run. Scripted provider output cannot establish general reasoning quality. Source `app/browser_research.py:109–338`.

### T03 · Two or more tools in one task

**PASS, real tools with scripted model.** In a fresh temp workspace, scripted search proposal, read proposal and final response. Expected both tools to execute in order, with the result supplied to continuation. Audit events ended in `search_files, read_file`, and a provider call contained the exact known fixture text. Source `app/orchestrator.py:1260,1693`, `app/tools.py:175`.

### T04 · File search followed by read

**PASS, real filesystem.** Seeded `fixture-note.txt` with a known value, requested a matching glob and read of the matched absolute path via scripted proposals. Expected both actions and exact content. Output included the read path and final text, and assertions verified exact content in the continuation. The scripted second request supplied the expected path, so this does not test spontaneous model conversion from matches to arguments. Source `app/filesystem_tools.py:188,210`.

### T05 · File creation followed by verification

**PASS, create and independent readback.** Sent a scripted create proposal with a new path and benign text, then read the file directly outside the tool. Expected a created status and byte-for-byte match. Output `Created …/fixture-note.txt (23 bytes written).` and `VERIFY content_match=True`. The one-response fake then exhausted its script and the CLI-facing string included `The provider could not finish the response.` The file outcome survived that continuation failure. Source `app/filesystem_tools.py:291–311`, `app/orchestrator.py:1693–1753`.

### T06 · Browser search and extraction

**PASS, live DuckDuckGo through registry. FAIL, shipped public regression.** Opened Brave through `open_browser`, ran `search_web` for “Playwright Python documentation”, followed by `get_page_content`. Expected navigation and observed page text. Actual `OPEN True`, `SEARCH True … 'http_status': 200`, `READ True available content_chars 1400 query_marker True`. This confirms extraction and does not score ranking or independently validate particular result links. Both built-in public-engine smoke tests fail the helper assertion before search. Google public search was not otherwise exercised. Source `app/browser_tools.py:116–242`, `tests/test_browser_end_to_end.py:1297–1320`.

### T07 · Multiple browser interactions

**PASS, scoped fixture research and DOM extraction. FAIL, one generic orchestration assertion.** Ran real Chromium against local paths with an isolated profile and scripted responses. Expected controlled navigation, reading and a usable final response. Multi-page research, rendered DOM observations and read with continuation passed (tests at lines 859, 896, 960 and 1251). The shipped one-turn launch/navigate/read case at line 558 expected `Reached first page` but returned deterministic launch/navigation lines. Its later content assertion was not reached. There are no exposed click/form/typing tools. Source `app/browser_context.py:52–190`, `app/orchestrator.py:1172,1260`.

### T08 · Invalid tool arguments

**PASS, scripted fixture.** Ran `tests/test_orchestrator_validation_retry.py:31,50,61`. Expected structured schema feedback, success after correction, no schema retry for boundary denial and a two-retry cap. Relevant cases passed. Chromium's separate policy/invalid navigation case stopped at launch helper and adds no evidence. Source `app/tools.py:107–123`, `app/orchestrator.py:1430–1452,1837–1892`.

### T09 · Unavailable LLM provider

**PASS, actual CLI and failing endpoint.** Set offline to true, configured local loopback port 1, then entered `Calculate 6 * 7` and a bicycle explanation question. Expected local fallback only for recognized capability and a readable outage for the other request. Observed `handled_by=local_fallback`, `The result is 42.`, then `All configured providers are currently unavailable for this request. ollama (llama3.2:3b): timeout`. App exited normally on `exit`. Source `app/orchestrator.py:189,1991`, `app/main.py:114–137`.

### T10 · Tool execution failure

**PASS, fixture.** Ran `tests/test_orchestrator_integration.py:66,77` with unknown and failed tools and the safety audit failure test. Expected a clear failure path without fabricated result or unnecessary follow-up. These assertions passed. Source `app/tools.py:218–220,282–315`, `app/orchestrator.py:2027`.

### T11 · Execution timeout

**PASS, real provider connection timeout and controlled research budget. FAIL, standalone real navigation timeout regression.** T09 emitted `cause_type=ConnectTimeout reason=timeout` and returned control in about 1.1 s per turn. `tests/test_browser_research.py:25` passed resource-limit and partial evidence checks. The real browser-navigation timeout test at `tests/test_browser_end_to_end.py:693` aborts before the timeout action, so that particular browser outcome remains unverified. Source `app/provider_manager.py:57–220`, `app/research_budget.py`, `app/browser_context.py:125`.

### T12 · Ambiguous user request

**PASS, fixture.** Created competing targets and supplied a selection. Expected clarify then resume the same bound operation without guessing. `test_ambiguous_followup_reads_selected_path`, `test_ambiguous_match_is_not_guessed` and generic cross-domain cases passed. Source `app/filesystem_tools.py:237–268`, `app/orchestrator.py:926–1061`.

### T13 · Request requiring confirmation

**PASS, registered writes/delete decline and generic approval policy in fixtures.** Ran confirmation bounds, changed-arguments/replay/expiry cases and declined deletion on a temporary target. Expected no mutation before approval or after refusal. `tests/test_safety.py:46–95,130–144` and `tests/test_main.py:37–48` passed. The HIGH phrase test uses generic policy; actual registered delete is ordinary CONFIRM. See S1/S5 for uncovered policy defects. Source `app/tools.py:252–275`, `app/confirmation.py:26–63`.

### T14 · Task cancellation

**PASS, pending choice and request cleanup. FAIL capability, active-job cancellation.** `test_ambiguous_cancel_and_new_request`, `test_compound_cancel_does_not_search_or_call_model` and the Chromium request-grant lifecycle scenarios ran and passed. Expected pending action to be discarded and request scope retired. No job-level cancel or cooperative running-task cancellation exists at the terminal entry, so the full active-task case cannot be performed as a user workflow. Source `app/main.py:114–137`, `app/orchestrator.py:950,1172`, `app/browser_navigation.py:107–137`.

### T15 · Long-running task

**PASS, bounded work under controlled limits. FAIL capability, durable long-running job.** Drove a continued tool sequence and research budgets to limits using fixtures. Expected completed results and explicit exhaustion instead of an unbounded loop. `test_tool_iteration_limit_returns_completed_results`, `test_cap_stops_and_resets_next_task` and `test_limits_preserve_partial_evidence` passed. No background job can be detached, monitored or resumed. Source `app/orchestrator.py:60–63,1287–1297`, `app/research_budget.py:37–64`.

### T16 · Context across messages

**PASS, controlled multi-turn task with real file operations.** Ran `tests/test_orchestrator_filesystem_context.py:28` through create, write, read, rename and follow-up read in one state. Expected recent file references and history to bind to confirmed operations. Cases passed. Source `app/session.py:126–310`, `app/filesystem_context.py`.

### T17 · Context across sessions

**PASS, isolation. Persistence unsupported.** Started separate conversation state instances and verified new state could not see the prior choice/entities. `test_expiry_and_separate_sessions`, `test_isolation_and_clear_do_not_touch_other_state` and `test_changing_conversation_identity_does_not_expose_previous_index` passed. CLI startup initializes SQLite without persisted history. There is no restore workflow to test. Source `app/session.py:92–124`, `app/main.py:65–74`.

### T18 · Model fallback after provider failure

**PASS, fixture. BLOCKED, live provider-to-provider fallback.** Injected rate/quota errors and healthy backup adapters. Expected routing of a fresh call to the next adapter, no repeated side effects, and browser evidence salvage only where supported. `test_initial_request_fails_over_once_and_preserves_tools`, `test_failover_passes_same_history_and_executes_only_backup_call`, `test_browser_recovery_continues_to_groq_or_reports_all_failures` and continuation pinning cases passed. Source `app/provider_manager.py:57–220`.

### T19 · Multiple tool calls

**PASS, sequential. PASS, safe rejection of parallel replies.** Ran fixture adapters with successive tool messages, then a multi-call reply. Expected previous tool evidence to persist in continuations, and unsupported simultaneous calls to stop before dispatch. `test_adapter_preserves_history_and_successive_native_tool_results`, `test_four_tool_followups_resend_prior_history_once_per_request` and `test_adapter_rejects_multiple_calls_before_dispatch` passed. Source `app/chat_provider.py:158–183`, `app/gemini_provider.py`, `app/ollama_provider.py:211–241`.

### T20 · Recognize inability to complete

**PASS, exercised failure and absence cases.** T09 verified an unsupported-by-local-capabilities request during an outage. The Chromium missing-topic fixture reported absence without requesting unwarranted synthesis. Expected no claimed completion. Other prompts can still end in unchecked model text. Source `app/main.py:124–133`, `app/browser_research.py:338–363`, `tests/test_browser_end_to_end.py:1148`.

## Chromium failure triage

- Eleven local-fixture tests stop at `tests/test_browser_end_to_end.py:46`: expected `Browser opened`, actual `Opened the browser.`. Affected behaviors include redirected URL propagation, navigation timeout, current-page observation, three interstitial cases, browser-close recovery, HTTP failure recovery, policy/invalid navigation, failed continuation replay and render-wait close. Their assertions after helper launch are unverified. Both public tests hit the same mismatch.
- The separate multi-tool test at line 565 expected model text `Reached first page`, actual launch and URL confirmations. Investigate response selection and subsequent evidence assertions before deciding whether to change the test contract or orchestration. The previously documented intermediate redirect recovery case did not appear in this run's failure list.
- The independent production DuckDuckGo smoke passed. It does not resolve the shared helper failure or the generic one-turn response mismatch. Test-side output expectations and behavior expectations need separate checks.

No full cloud conversation, cross-provider live model continuation, authenticated YouTube read/write, Windows media control, playlist queue, live weather, coverage percentage, fault-tolerant background job or long-run stress test is established by these executions.
