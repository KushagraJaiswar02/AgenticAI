# Prioritized development roadmap

Effort is one engineer's estimate in focused working days. Complete P1 before publishing a security-sensitive demo. Several isolated efforts can be scheduled independently.

## Priority 1 · Must fix

### P1.1 · Correct filesystem mutation and approval semantics · 2–3 days

**Problem.** Create can overwrite, protected-path coverage differs across verbs and the registered delete confirmation is weaker than documentation implies.

**Implementation and dependencies.** In `filesystem_tools.py`, `filesystem_security.py`, `tools.py`, `policy.py` and `confirmation.py`, make create exclusive, centralize protected source/destination policy, use atomic writes when feasible and require the documented destructive approval. Depends on defining Windows file-identity and replacement semantics.

**Acceptance and tests.** Existing bytes survive creation collisions. Sensitive sources and destinations are denied consistently and the concrete delete rejects normal approval. Test temp-file collisions, protected targets, replay, injected I/O error and concurrent targets. See S1/S2/S5/S6.

### P1.2 · Enforce task and egress scope in execution · 3–5 days

**Problem.** Tool publication and static risk levels do not bind execution to user intent. Evidence can influence a model proposal outside the desired scope.

**Implementation and dependencies.** Add a per-request authorization context checked before preflight side effects and execution. Encode allowed verbs and resources for the initial portfolio workflow. Require verified target and explicit approval for external account mutations, and provide an enforceable network-off configuration. In `orchestrator.py`, `tools.py`, `policy.py`, `provider_manager.py`, `youtube/rating_tools.py` and `browser_navigation.py`. Depends on P1.1 policy decisions and a named egress model.

**Acceptance and tests.** Synthetic untrusted evidence cannot widen the task scope or authorize a side effect. Test controlled false proposals across generic continuation, direct paths, nested dependencies, browser research and mismatched media state. Confirm offline egress behavior with a stub transport.

### P1.3 · Remove sensitive diagnostics, patch dependencies and bound I/O · 2–4 days

**Problem.** Default diagnostics retain free text, known package advisories exist, and several operations have unbounded local reads.

**Implementation and dependencies.** Supply content-free event schemas and retention in `tools.py`, `audit.py`, `metrics.py` and `logging_config.py`. Bound file reads, listings, traversal and confirmation preview before serialization. Resolve patched runtime and dev constraints and record tested Python/browser versions. Depends on the outcome logging schema with P1.2 and reproducible dependency resolution.

**Acceptance and tests.** Canary text is absent from stdout/stderr/JSONL and traces, metrics remain correlatable, scans show the reported advisories resolved, and large fixtures return a clear partial/limit status with bounded memory. Run package scan, `pip check`, full test and browser suites.

### P1.4 · Restore browser and provider verification gates · 2–4 days

**Problem.** 12 Chromium tests fail and both public smoke tests stop at launch assertions. SDK fixtures do not prove deployed provider capability.

**Implementation and dependencies.** Specify which launch acknowledgement is the visible contract, test browser state independently of prose and resolve the multi-step render mismatch. Add an offline CI lane, Chromium fixture lane and credential-gated public/provider smoke specs. Use production composition in fixtures where practical. Correct README registry, approvals, provider ordering, offline mode and Windows behavior statements. Depends on P1.3 packages for live credential checks.

**Acceptance and tests.** Fixture/browser gates go green with no covered steps skipped because of output assertions. Each demo provider passes single text and single tool continuation smoke using non-sensitive content. Failure flows are reproducible. README claims map to a test with environment and date.

### P1.5 · Verify completion and distinguish partial outcomes · 2–3 days

**Problem.** A boolean tool result conflates accepted, completed, unresolved and unconfirmed actions. Generic model final text can overstate progress.

**Implementation and dependencies.** Introduce explicit per-step statuses for the chosen workflow, render from verified effects, retain completed results during provider loss and set a whole-task time limit. Keep native result pairing and avoid automatic replay of uncertain mutations. Target `orchestrator.py`, `tools.py`, `session.py`, `provider_manager.py` and media tools where they feed shared status. Depends on P1.1's mutation contracts.

**Acceptance and tests.** A created report matches readback bytes. A failed synthesis or uncertain mutation yields a truthful partial status. Inject failure after an effect and verify no duplicate write across the recovery path. Test deadline behavior and completion rendering.

## Priority 2 · High value

### P2.1 · Build one end-to-end research-to-file workflow · 4–6 days

**Problem.** Research and file tools are demonstrable separately, with no robust goal-level control across them.

**Implementation and dependencies.** Use typed objectives, an explicit read-only research phase, authorized save target and independent readback. Add bounded, deterministic recovery/stop rules for missing evidence, provider loss and confirm/decline. Reuse `browser_research.py`, `research_budget.py`, filesystem tools, provider manager and registry. Requires P1.1–P1.5.

**Acceptance and tests.** A single prompt reaches verified final bytes and source evidence on fixtures. Variants cover partial evidence, missing path, stale approval, tool failure and provider loss, with reproducible traces and zero real user data.

### P2.2 · Consolidate composition and adapter contracts · 2–4 days

**Problem.** Different registry assembly, tool-name lists and provider edge cases drift. The central orchestrator is hard to extend safely.

**Implementation and dependencies.** Share a production app/registry builder with tests and tools. Store execution scope, schema exposure and result metadata in the tool contract. Extract one workflow at a time from the large orchestrator. Define provider conformance tests for history, tool IDs, error shape, usage and owner pinning. Depends on settled P1 policy/result contracts.

**Acceptance and tests.** A new simple tool reaches CLI, diagnostics and tests through one registration. A new provider passes common and provider-specific contract cases. Existing app/tool behavior passes fixture regressions. Diff schema publication and compare traces against the baseline.

### P2.3 · Add cooperative cancellation and progress to the chosen workflow · 2–4 days

**Problem.** Blocking terminal prevents explicit user cancel/status while work runs.

**Implementation and dependencies.** Use cancellable checkpoints between bounded operations, thread-safe progress events and a clear terminal cancel path. Mark committed actions and retire browser grant state after cancellation. Target `main.py`, `orchestrator.py`, `research_budget.py` and `browser_context.py`. Depends on P1.5 statuses and P2.1 workflow boundaries.

**Acceptance and tests.** Cancelling sends an observable event, prevents subsequent actions, preserves verified completed actions and closes request authority. Tests cover cancellation before an action, during a delayed fixture operation and after commit.

## Priority 3 · Future enhancements

### P3.1 · Persist task checkpoints if restart continuity is needed · 3–5 days

**Problem.** Restart loses state and choices. Diagnostics cannot recover task progress.

**Implementation and dependencies.** Store explicit task checkpoints and bounded, user-controlled facts in SQLite. Separate consent to store evidence from operational state. Do not replay mutations with uncertain outcome. Build on `database.py`, `session.py` and the status model from P1.5/P2.1.

**Acceptance and tests.** Task resumes from a verified checkpoint across process restart, sessions remain isolated and the user can remove stored history. Test crash between execution and commit, data deletion and unrecognized schema version.

### P3.2 · Expand browser interactions only for a concrete workflow · 4–6 days

**Problem.** Current browser tools cannot complete a workflow that requires clicking or typing in a form.

**Implementation and dependencies.** Add a narrow allowlist of deterministic interactions and post-action observations, with origin-scoped authorization and approval for consequential actions. Extend `browser_tools.py`, `browser_navigation.py` and `browser_observation.py` after P1.2 and a stable Chromium suite.

**Acceptance and tests.** Demonstrate a useful fixture workflow, verified DOM postconditions and fail-closed behavior when targets, origins or approval context change. Test browser closure, timeouts and ambiguous selectors.

The portfolio release gate is one reliable scoped workflow, a clean dependency scan, enforced mutation safety and reproducible evidence. Voice, multiple agents and a richer UI are unnecessary for that gate.
