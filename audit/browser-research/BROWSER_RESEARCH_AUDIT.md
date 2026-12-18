# JARVIS browser research audit

7 December 2026. Work continued on `overnight/tasks-3-to-7` from the existing remediation worktree. The original audit and the prior remediation reports were preserved.

## Root causes

- **Weak entry routing.** Only prompts beginning with “research” reached the bounded research loop. A normal “find official documentation” request could stay in the generic model loop. A request that included “tutorials” or “resources” could hit YouTube discovery first. Generic browser proposals could end after launch or after a search page loaded.
- **Search success described navigation.** `search_web` could report `navigated` even when the current search surface contained no verified result links. The research extractor depended on a general page walker, and candidate results carried uneven descriptions. The generic model follow-up received browser state, which was easy to confuse with evidence.
- **Candidate restrictions were applied in the wrong place.** When the search returned results from several publishers, research kept only the first-ranked origin. That made legitimate multi-source coverage impossible even though each approved navigation already had its own origin grant. Same-page link-following still requires a same-origin eligible link.
- **Extraction clipped away useful distinctions.** The research loop passed each observed body through generic chat compaction, which kept up to three 500-character chunks and labeled matches truncated when that cut text. A focused article read also dropped the planner’s aliases. In a real React run this meant the live browser loaded “Render and Commit” and “Profiler” but the extractor searched for “rendering performance” and “profiling” alone. A separate fixture showed that ignoring one-character identifiers made “feature Y” match “feature X.”
- **Completion did not measure what the user requested.** Matching every extracted topic was sufficient even if the user requested three credible sources. Incomplete runs could still call synthesis. A synthesis response could name links the browser never read. The research path had no handoff to an independently verified workspace report.
- **Intermittent Chromium recovery.** Repeated fixture runs captured `Page.goto ... interrupted by another navigation to "chrome-error://chromewebdata/"`. The original redirect was correctly blocked, but its delayed Chromium error document could interrupt the next separately granted navigation. The recovery now revokes the failed grant and allows the internal document to settle. It retries the specific interruption once only if the new request has yet to pass Fetch authorization.

## Source and completion changes

Search now exposes visible candidate destination URLs, result labels and sanitized snippets where present. Empty and interstitial search pages trigger bounded alternate routes. The bounded research planner chooses actual observed candidates and navigates articles, using source hints and relevant in-page guides to narrow its queue. Search previews are never used as inspected article text.

The research state distinguishes discovered, navigated, extracted, accepted and failed/rejected URLs. Canonical and recognizable translation variants do not inflate the requested source count. A unique source needs at least one substantive matching excerpt. A complete result requires every topic and the requested count. Partial responses use collected excerpts and disclose the gap without asking a model to explain the missing evidence. Complete synthesis receives the evidence bundle and can cite only observed URLs, and the renderer appends the inspected source list.

A final explicit Markdown filename authorizes one exclusive creation whose bytes are independently read back. Partial coverage and collisions leave saved data intact. The registry’s scoped report allowance binds both the normalized path and exact content, and exists only around that single trusted create call.

## Changed files

- `app/browser_tools.py`, `app/browser_context.py`, `app/browser_observation.py` — search-result extraction, no-result state, alternate search, canonical metadata and focused observation windows.
- `app/browser_navigation.py`, `app/browser_context.py` — recovery from the narrowly identified Chromium error-page race.
- `app/browser_research.py` — recognition, queue/ranking, source identities, counters, completion and evidence-bound synthesis.
- `app/orchestrator.py`, `app/policy.py` — written/literal local routing, count diagnostics and typed report creation/readback at the tool boundary.
- `tests/test_browser_research.py`, `tests/test_browser_end_to_end.py`, `tests/test_remediation_scenarios.py`, `tests/test_metrics.py` — evidence and scope assertions, search recovery, named report and regression coverage.
- `audit/browser-research/` — these five reports.

[Pipeline design](RESEARCH_PIPELINE_DESIGN.md) · [Live validation](REAL_WORLD_VALIDATION.md) · [Test results](TEST_RESULTS.md) · [Remaining limitations](REMAINING_LIMITATIONS.md)
