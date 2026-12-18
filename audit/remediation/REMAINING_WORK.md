# Remaining work

Estimates are focused engineer-days. These items follow the verified fixes and known limitations in the [security report](UPDATED_SECURITY_REPORT.md).

## Priority 1

1. **Give a turn enforceable action and resource scope · 3–5 days.** Derive explicit operation and path slots for the supported workflows. Use normalized path identities and origin-scoped egress at the registry. Check authority before resolving side-effectful dependencies and carry evidence provenance across turns. Depends on defining which mixed browser/workspace actions users may authorize. Demonstrate rejection of unrelated proposed reads and writes in every allowed phase, including after an approval.
2. **Build a verified research-to-file workflow · 4–6 days.** Add research completeness, independent source-origin count and a named report destination as typed state. Search and inspect eligible credible sources. Only create when evidence and authority requirements pass, otherwise show partial results. Use exclusive creation and independent readback. Depends on task scope and status contracts. Re-run scenario A against multi-origin fixtures and an identified set of real sources.
3. **Make intended replacement and destructive operations identity-safe · 2–4 days.** Use appropriate Windows and POSIX file handles and atomic replacement. Test race-safe copy/move and ensure unconfirmed partial I/O is visible. Depends on choosing OS contracts for symlinks, junctions and hard links.
4. **Establish production provider confidence · 2–3 days.** Measure warm/cold Ollama and test one explicitly sanctioned cloud demo endpoint with simple text, one native call and a continuation. Track timeouts, latency and tool selection quality. Keep native ownership and no-mutation replay guarantees. Depends on a tagged demo environment and the patched dependency constraints.

## Priority 2

5. **Add bounded local content inventory · 2–4 days.** Implement text matching and provenance within allowed paths, redact output conservatively, and distinguish references from values without sending raw values to a model. Prove exhaustive/partial status semantics. C/M are starting fixtures.
6. **Cooperative stop and explicit partial status · 3–5 days.** Add a task deadline that also controls providers where feasible, progress events and cancel behavior between actions. Retain verified effects and report uncertain outcomes. Build on the registry scope and research result representations.
7. **Make integration runs reproducible · 1–3 days.** Separate the offline lane, local Chromium lane and public/browser-provider smoke in CI. Retain safe artifacts and check flaky recovery with repeated jobs. Keep runtime and dev dependency resolution explicit and scan regularly.

## Priority 3

Add restart-resumable records only after there is one stable verified workflow. Keep retention user-controlled and prevent replay of unresolved writes. Additional media, UI and browser interaction capabilities have lower priority than release gate reliability.
