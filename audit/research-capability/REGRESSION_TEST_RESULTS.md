# Regression test results

## Reproduction before the fixes

The two exact historical inputs are in [research_assignments.json](../../tests/data/research_assignments.json). Focused tests were run before patching.

- Authentication research source count expected 3 and received 1.
- The report-save test reached the old filename check, rejected the explicit destination followed by workspace and readback language, and recorded no creation.
- A budget test gave the workflow one article slot. The old search operation consumed it, so no article was opened or read.

The prior task records are identified and traced in [Root cause analysis](ROOT_CAUSE_ANALYSIS.md).

## Scripted results

Run `python -m pytest tests/test_research_assignments.py tests/test_browser_research.py tests/test_safety.py -q`. The exact-prompt integration test uses the production orchestrator, request policy and filesystem tools with controlled browser and LLM responses. It verifies three distinct page reads for authentication and five stage-specific page reads for MERN. In each case file creation is followed by a separate `read_file`. The test compares exact filenames and source URLs. It also checks the requested MERN sections.

Other regressions cover count phrasing, target syntax and ambiguity, independent budgets, stage-level floors and prerequisites, search/navigation/extraction/planning failures, fallback search after an unproductive publisher, a follow-up pass with deduplication, synthesis provider failure, confusingly similar headings and bounded synthesis correction for an uninspected citation. Scripted evidence is synthetic.

## Live method

On 2026-12-07 local time, the original inputs were sent through the JARVIS CLI loop with the configured `gemini-3.5-flash-lite` provider, fallback disabled, and a real Playwright Chromium session. Input was supplied from the fixture to avoid changing the prompt. Browser tools ran normally and instrumentation captured their outcomes and the research state. The workspace and metrics output were isolated in a temporary directory. The default ceilings included 8 article opens, 8 searches, 12 extractions and 24 combined browser operations. The harness checked each expected report path independently after the CLI finished.

## Live iterations

- **Initial patched run.** Authentication parsed 3 and the correct filename; 3 searches, 10 article attempts, no successful article opens, and no accepted evidence. The failure path remained concentrated on one publisher and ran out of time. MERN ran five stages, made 5 searches, opened 8 pages and extracted and accepted 4, across four stages. Authentication had no accepted evidence. Both reports stayed unsaved.
- **Search and stage allocation rerun.** Authentication made 3 searches and opened 8 pages. Three produced excerpts and one was accepted. Cookie evidence remained unresolved. MERN made 5 searches, opened 8 pages, extracted and accepted 6, and returned evidence in all five stages. Order lifecycle completed with two pages. Authentication, inventory, checkout/payments and system architecture were partial. The accepted sources included documentation from OWASP, MongoDB and Stripe plus supplementary engineering material. Both reports stayed unsaved. Task IDs were `d62b4afc-4c99-4451-82f8-1744b4ff6258` and `e5a62090-9e3f-47a7-8d60-5f4e058490ab`.
- **Heading and citation failure observed.** A subsequent authentication run opened and extracted three pages from OWASP and marked coverage complete, but two pages counted through overlapping headings (XSS and SSRF for a CSRF query). Synthesis returned unusable or uninspected citation output. The save gate rejected the response. The heading matcher now uses a minimum term overlap for multi-word heading matches and the synthesis flow allows one checked correction for invalid output.

## Final validation

**Authentication, task `486845ff-20ef-4116-888e-0b91b99fc5d2`.** JARVIS parsed a three-page minimum and the workspace report name. It ran one search, made seven article navigation attempts including redirect work, opened three distinct articles and extracted and accepted all three. Evidence came from OWASP's Web Security Testing Guide pages on [CSRF](https://wstg.owasp.org/latest/10-Session_Management/05-Cross_Site_Request_Forgery/), [logout functionality](https://wstg.owasp.org/latest/10-Session_Management/06-Logout_Functionality/) and [cookie attributes](https://wstg.owasp.org/latest/10-Session_Management/02-Cookies_Attributes/). One destination recorded a failed page outcome. Gemini made two calls. JARVIS created `auth-security-test.md`, performed an independent `read_file` and matched the full content. The harness separately found the file and measured SHA-256 `45cfa73a92b4ee3ef24624b7bd06aba59bf55b14e7b283d1f8a2ce243732db5c`. Human review found that the report mentioned HttpOnly but did not give it a dedicated recommendation. This run establishes live save and readback, with a remaining synthesis coverage gap.

**MERN, task `ccbcbae4-7585-4700-8913-9724dea37076`.** JARVIS preserved five stages, their individual source floors, diverse sources, the workspace filename, twelve sections and both scenario counts. It ran five searches and opened eight distinct pages. Eight extraction calls yielded six relevant pages, which it accepted across all five stages. Two pages had no qualifying excerpt. Each stage was partial in this run:

- Authentication accepted two OWASP pages. Session invalidation remained open.
- Inventory accepted one MongoDB page. Reservation, concurrent purchases, race conditions and expiry remained open.
- Checkout and payments accepted one Stripe page. Initiation, callbacks, signatures, duplicate events and failed payments remained open.
- Order lifecycle accepted one supplementary page. State transitions and cancellation remained open.
- System architecture accepted one supplementary page. Frontend, MongoDB and payment provider integration remained open.

The workflow spent 21 of 24 iterations. The article cap prevented another collection pass. It used one Gemini call for the stage queries and did not call synthesis or either filesystem tool. The independent check found no `jarvis_research_assessment.md`. The live outcome demonstrates staged discovery and honest partial delivery. The scripted test establishes the verified save path when the inputs meet the evidence and structure guards.

The full verification includes Chromium navigation and public search by opting in from PowerShell before running pytest.

```powershell
$env:JARVIS_TEST_REAL_BROWSER = '1'
$env:JARVIS_TEST_PUBLIC_SEARCH = '1'
python -m pytest -q -rs --tb=short
```

Final suite result was **1,058 passed and 2 skipped** in 261.38 seconds. The skips were the separately gated live Windows media session test and a filesystem symlink test on a host where symlink creation is unavailable. `git diff --check` passed. The seven audit files and their relative links were verified.
