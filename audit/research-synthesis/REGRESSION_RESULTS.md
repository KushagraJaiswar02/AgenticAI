# Research-to-synthesis regression results

The final focused suite passed **88 tests**. The combined rerun with the two affected Chromium report fixtures passed **90 tests**.

```powershell
python -m pytest tests/test_research_synthesis.py tests/test_research_assignments.py tests/test_browser_research.py tests/test_gemini.py tests/test_safety.py -q
```

The original Git prompt is a verbatim fixture. Its integration uses the real orchestrator and filesystem tools with controlled browser and provider responses. Browser fixtures use the same passage selector as Chromium. The synthetic run checks three distinct manuals, independent evidence for both diff modes, the final section name, all three worked examples and the separate report readback.

The tests inject empty Gemini SDK output, malformed JSON, invalid citations, uninspected URLs and evidence IDs, unsupported factual text, omitted findings, unrelated heading matches and a missing `--staged` passage. They check that correction reuses an identical evidence packet with no repeated browser calls. A process interruption after the durable checkpoint is simulated by a provider raising `KeyboardInterrupt`. A new orchestrator loads the SQLite snapshot, issues no browser calls, verifies the file and clears the completed checkpoint. Additional cases cover a partial report kept in chat, explicitly authorized partial file creation and rejection of a mismatched readback.

A controlled provider failure can still produce a verified extractive report when every requirement has valid evidence. An older MERN fixture now correctly yields partial findings because it supplies no inspected evidence for its requested failure-scenario analysis. This change deliberately removes the former behavior of accepting a correctly shaped synthetic narrative without checking its source support.

An existing Chromium save/readback fixture initially failed because it supplied the requirement only as a heading and its provider reply was free-form text. The fixture now supplies supporting prose and a structured response using the observed evidence ID. The existing no-save status message was also retained for partial reports while displaying their findings. Neither fix relaxed evidence validation or changed the file verification assertion.

Live outcomes are recorded separately in [LIVE_VALIDATION_RESULTS.md](LIVE_VALIDATION_RESULTS.md).

## Full suite

With real Chromium and public search enabled, the final suite finished with **1,079 passed and 2 skipped** in 241.61 seconds. The skips were the separately opted-in live Windows media session test and a filesystem symlink test on a host where symlink creation is unavailable. `git diff --check` passed.
