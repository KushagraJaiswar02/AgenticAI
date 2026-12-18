# Browser research regression tests

## Final suite

**1,032 passed, 0 failed, 2 skipped in 223.39 seconds.** Real Chromium and public browser verification ran. The two skips were live Windows SMTC capture and unavailable Windows file-symlink creation privileges.

Command used with installed Python 3.13.5, patched pytest 9.2.0, Playwright 1.63.0 and existing Chromium binaries:

```powershell
$env:JARVIS_TEST_REAL_BROWSER = '1'
$env:JARVIS_TEST_PUBLIC_SEARCH = '1'
python -m pytest -p no:cacheprovider -q -ra --tb=short
```

The prior remediation baseline had 1,026 passing tests and two skips. Intermediate runs in this change caught regressions in redacted search-result labels, exact keyword matching, the generic browser recovery route and prior response-text assertions. Current assertions check observed behavior and the new evidence contract.

## Requested cases

- **A · Search landing page with no verified results.** `test_search_recovers_from_homepage_or_challenge_and_reads_three_articles[no_verified_results]` verifies that a successful navigation with no candidate anchors does not enter synthesis and that the alternate route finds three sources. The real Chromium React fixtures verify result-anchor retrieval and actual source navigation.
- **B · CAPTCHA.** The `[blocked]` variant verifies controlled alternate search and excludes the verification page. Real Chromium interstitial cases assert consent/challenge status and actual navigation metadata.
- **C · Three actual source articles.** The search recovery test checks that every article was opened and extracted and that the synthesis bundle omits the search preview. The three sources come from separate fixture origins.
- **D · Follow relevant detail links.** `test_autonomous_research_locates_sources_without_model_tool_calls` checks nested guides, known URL use and no repeated navigation. The live React run followed a relevant same-origin link to the English memo page.
- **E · Duplicate and translation identity.** `test_failed_irrelevant_and_translated_pages_do_not_inflate_source_count` includes a locale subdomain and path alias for a source already read, with no extra source credit. Real URL reuse and redirect cases remain in the Chromium suite.
- **F · Official written docs.** `test_g_search_select_navigate_extract_and_cite` includes “tutorials” in an official written request and exercises the production register containing YouTube discovery. It verifies the actual browser search, article and precise citation with no YouTube execution.
- **G · Successfully opened irrelevant page.** The source-count regression opens an unrelated page and records `no_relevant_evidence` with no count credit.
- **H · Failed navigation.** The source-count test records an HTTP error. The Chromium intermediate-redirect regression checks the blocked redirect and a later explicit navigation. HTTP 404 recovery and timeout cases verify no success claim for unread pages.
- **I · Three requested, two accepted.** The source-count regression verifies two retained sources and a textual `2 of 3` gap. The synthesis provider is not called.
- **J · Synthesis and URLs.** The three-source fixture verifies provider input and inspected URLs in the rendered answer. In the public React check, all three observed URLs were preserved with completion state.
- **K · Research to file.** `test_research_saves_and_reads_back_the_named_report` uses a real Chromium fixture and production CLI. It verifies create → read at the registry, exact bytes on disk and the collected source URL in the Markdown.

Nine targeted research cases passed in 25.41 seconds. Five public browser, scoped navigation, intent and report cases passed in 40.71 seconds. The blocked-redirect recovery regression passed three additional isolated Chromium runs. These runs overlap the full suite.

[Live React evidence](REAL_WORLD_VALIDATION.md)
