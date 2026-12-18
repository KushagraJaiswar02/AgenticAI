# Test results

[tests/test_answer_depth.py](../../tests/test_answer_depth.py) covers the brief, factual, explanatory, comparison, implementation, troubleshooting, audit, research and artifact modes. Integrated fixtures verify zero tools for the HTTP question, dependency-aware checkout scopes despite explicit brevity, independent research and response depth, and completion after actual artifact readback.

Evidence fixtures cover HttpOnly discussion against CSRF, atomic updates against reservation and expiry, and debugging metadata against webhook verification. They also cover a generic passage reused for unrelated objectives, clipped prose, classified source authority, direct contradictions, unsupported inference premises, and deterministic evidence selection by passage ID.

Existing suites retain failure coverage for blocked navigation, failed search, exhausted budgets, synthesis correction, interrupted execution, recovery without revisiting accepted pages, partial reporting and readback mismatch. Mock responses and local Chromium fixtures are separate from the real Gemini and public browsing runs in [LIVE_VALIDATION.md](LIVE_VALIDATION.md).

A focused run on the implementation passed **121 tests**. The full Chromium and public-search suite passed **1,105 tests with 2 skips** in 268.07 seconds. The skips were the separately gated Windows media session test and unavailable symlink creation. The targeted rerun after the last passage-integrity check passed **137 tests**, including real Chromium, public search and the remediation scenarios. A non-browser full run also passed with the browser opt-ins disabled.
