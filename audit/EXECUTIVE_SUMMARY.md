# JARVIS executive audit

**Assessment:** JARVIS is a bounded agent prototype and a credible integration project. It executes allowlisted tools, feeds their results back to a model and supports a specialized multi-page research workflow. It is suitable for a scoped portfolio demo using disposable data. Filesystem safety, Chromium regressions and live provider evidence need work before broader claims or use on valuable workspaces.

Audited `0dd6562` on Windows, 6 December 2026. The application was inspected at its ordinary CLI, registry and provider boundaries. Existing packages were reused and tests ran from a disposable tracked snapshot. Only these audit reports were added to the repository.

## What works

- **Actual local execution.** The production CLI returned 42 when Ollama was unavailable, then gave an intelligible outage for an unrelated conversational question. A scripted model drove actual temporary-file creation, independent content readback and a search → read chain with provider-visible evidence.
- **Actual browser activity.** Production Brave search via DuckDuckGo returned HTTP 200 and bounded page text. The real Chromium fixture suite also passed multi-page research, rendered DOM extraction and scoped authorization cases. Live search used no model.
- **Provider and tool engineering.** Four adapters share normalized conversation and tool interfaces. Fixture tests verify initial failover, continuation pinning, validation feedback and sequential execution. The production registry has 38 tools across utilities, workspace, browser and YouTube.
- **Working context.** In-session conversation, recent files, media references, clarification and typed entities have substantive implementations with expiry and isolation coverage. Exact approval tokens and browser-specific egress/navigation controls provide useful enforcement points.

## Release blockers

- **Create can overwrite.** The LOW-risk `create_file` implementation writes into an existing file when content is present. Protected filename checks also vary across file actions, and the concrete delete uses ordinary approval. See S1/S2/S5. [Security findings](SECURITY_AUDIT.md)
- **Sensitive content can appear in diagnostics.** Tool arguments and result previews can retain file text, browser evidence or queries despite redaction. Static risk metadata leaves some actions broader than the user's request. [Security findings](SECURITY_AUDIT.md)
- **Dependency advisories affect the installed environment.** OSV matched `certifi`, `pyasn1`, `pip` and `pytest`. The certifi trust-bundle advisory warrants early remediation before credential-bearing release checks. [Dependency check](SECURITY_AUDIT.md#dependency-check)
- **Browser regression gate is red.** Default regression yielded **919 passed, 1 skipped**. Local Chromium yielded **57 passed, 12 failed, 2 skipped**. Eleven local failures and both separately run public smoke cases stopped on a shared launch-text assertion. The remaining local failure concerns the final response for a launch/navigate/read chain. [Test results](TEST_RESULTS.md)
- **Capability boundaries matter.** Conversation history is process-local. Live cloud interoperability, YouTube OAuth/ratings and actual SMTC control were not exercised. Generic planning, durable task execution and cooperative cancellation are missing. [Capability matrix](CAPABILITY_MATRIX.md)

## Five priorities

1. Make creation exclusive and enforce file protections and deletion approval consistently.
2. Bind tool authority and egress to the user request.
3. Remove contents from default diagnostics, patch affected dependencies and bound local I/O.
4. Restore real Chromium regression gates and run an authorized smoke against the provider selected for the demo.
5. Distinguish verified, partial and unknown outcomes, then demonstrate one research-to-file workflow with independent readback.

## Reports

- [Architecture and execution flow](ARCHITECTURE_AUDIT.md)
- [Capability and registered tool inventory](CAPABILITY_MATRIX.md)
- [Security and dependency findings](SECURITY_AUDIT.md)
- [Agentic maturity and engineering gaps](AGENTIC_AI_GAP_ANALYSIS.md)
- [Prioritized development roadmap](DEVELOPMENT_ROADMAP.md)
- [Test matrix and failure evidence](TEST_RESULTS.md)
- [Resume, demo and interview guidance](RESUME_AND_DEMO_GUIDANCE.md)
