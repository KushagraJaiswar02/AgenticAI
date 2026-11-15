# Overnight tasks

Branch: `overnight/tasks-3-to-7`. Baseline `ecd18fc` records the existing work through Task 2a, which was uncommitted at the start of this run. Baseline suite: 886 passed, 74 skipped. Task 2a is unit-tested, not run live.

## Task 3

Discovery numbers its results, binds a typed collection in the reference store, then stores a pending choice consumed by `_continue_discovery`. One call site needs the same binding: successful local `youtube_search` in `_run_youtube_request`. Provider-selected `youtube_search` is blocked and does not produce a separate result path.

- Status: done. Confirmed separate search rendering and type-blind pronoun substitution. Search uses discovery's choice binder and selection handler. Directory references use recent directories. Compound cancellation clears the pending choice.
- Files: app/orchestrator.py, app/session.py, app/path_resolver.py, app/filesystem_context.py, tests/test_overnight_context.py, tests/test_youtube_conversation.py.
- Tests: three search choice forms, empty list, compound cancel, and create-then-list. Updated an enum-validation fixture to avoid the new intentional empty-choice guard.
- Suite: 892 passed, 74 skipped. Unit-tested, not run live (YouTube results and playback, real-provider pronoun selection).
