# Unified conversation context — Phase 1 implementation report

Implementation date: 2026-11-09. This report concerns only the reviewed context-foundation Phase 1. It does not change the existing Phase 1 correctness gate or ledger.

## Inspected architecture and discrepancies

`ConversationState` in `app/session.py` is the existing per-CLI-session owner. The repository has `PendingClarification` and `PendingConfirmation`, not the `ConversationSession`, `PendingChoice` or `ChoiceRequest` classes suggested in the request. The CLI creates one state alongside filesystem, browser and YouTube contexts and previously closed the browser at exit. The entity index is attached to that existing state; it is not a second session manager. The three architecture documents were read. Their turn-based lifetime was a proposal: this foundation uses a fixed, configurable wall-clock TTL so it can be tested independently of turn processing; future turn-based semantics require review.

## Entity model

`app/entity_context.py` defines strict Pydantic `EntityReference` and `EntityProvenance`. References require canonical UUID strings for entity and conversation, a validated lowercase type and domain identifier, a nonblank label, aware timestamps and provenance (source tool and operation; optional request ID). External IDs are optional and kept exactly, including case. Type and domain are validated identifiers rather than a closed enum, so future domains can be introduced without editing an enum; an optional namespace is supported in the entity type.

Attributes are a bounded mapping of at most 16 validated scalar values. Keys have a restricted format and obvious sensitive/content keys are rejected; text is bounded and control characters and non-finite numbers are rejected. Nested arbitrary objects, full responses and page/transcript contents are not accepted. These checks are not a general secret scanner: callers must avoid putting sensitive values in IDs, labels, provenance or allowed attributes. The index neither logs nor persists entities.

## ConversationState and API

Every `ConversationState` constructs its own `EntityIndex` as `state.entities`, bound to the state's UUID. The index API is:

- `register(entity)` — validate and deep-copy a reference; reject another owner's reference, expired/future values, duplicate internal IDs or a full index.
- `get(entity_id)`, `by_type(entity_type)`, `recent(entity_type=..., limit=...)` and `by_external_id(source_domain, external_id)` — return only unexpired deep copies. External-ID matching is exact; distinct entity IDs may have the same external ID and are all returned.
- `touch(entity_id)` — update recency only; `is_expired(entity_id)` reports true for an expired or missing ID.
- `remove_expired()` and `clear()` — discard references. `state.clear_entity_context()` clears only the index. `state.close()` closes and clears it and prevents further registrations; CLI shutdown calls this before its existing browser cleanup.

`conversation_id` is mutable in the pre-existing dataclass, so access through `state.entities` detects a changed ID and refuses to expose the old index. Isolation is object ownership, not a process-wide identity registry or a security boundary against code intentionally sharing an index object. The index carries no grants or execution capabilities. Existing policies and tool validation remain mandatory.

## Lifecycle and configuration

Defaults are `entity_ttl_seconds=3600` and `entity_max_count=50`, configured per `ConversationState` constructor; accepted TTL is greater than zero and at most 86400 seconds, and the count is 1–1000. A callable `entity_clock` can be injected and must return an aware datetime; default is UTC now. Registration rejects future timestamps and expired records. Expiry is the earlier of an explicit `expires_at` and `created_at + TTL`. `touch` changes only `last_referenced_at`: it never extends expiry. At the exact deadline, retrieval returns no entity. `remove_expired` performs explicit cleanup; expired items are also omitted on reads and pruned on a successful registration. When timestamps tie, later registration appears first.

No automatic background cleanup or restart persistence is introduced. Index cleanup does not alter pending clarification, filesystem context, browser context, YouTube state or Windows SMTC. `state.close()` explicitly ends the reference lifecycle; normal object destruction also releases objects that are not otherwise referenced.

## Tests and preserved behavior

`tests/test_entity_context.py` covers strict models, invalid metadata/IDs, provenance, exact external IDs, duplicates, same-type references, recency, fixed TTL, expiry and cleanup, isolation, bounded capacity, atomic failures, defensive copies, owner changes, close and the fact that an entity does not change policy evaluation. Existing clarification, filesystem, browser and YouTube tests remain unchanged. No domain adapter, pronoun resolver, tool execution behavior, provider, navigation rule or persistence backend was added.

## Limitations and next phase

No existing tool registers entities automatically; `state.entities` remains empty until a future caller explicitly registers one. Phase 2 needs validated adapters at the tool-outcome boundary, source/provenance rules, and integration tests before entities can be used for references. Phase 1 adds no authorization or protection to a caller that bypasses the index and directly supplies an ID to another subsystem. No cross-process persistence or synchronization is provided. Existing external-ID validation and each domain's policy remain responsible for actual use.

The leading-hyphen YouTube video ID launcher issue remains separate and is documented in [the architecture audit](CONTEXT_ARCHITECTURE_AUDIT.md). No claim is made that it is fixed here.

## Verification

Targeted tests: 157 passed in the combined session/clarification/filesystem/browser/YouTube run, followed by 23 passed in the final entity-only run after the tie-ordering regression was added. Full real-browser-enabled suite results are recorded below after completion.

Full suite: `$env:JARVIS_TEST_REAL_BROWSER='1'; .\.venv\Scripts\python.exe -m pytest -q -rs` completed in 171.75 seconds: **718 passed, 0 failed, 0 pytest errors, 3 skipped**. Chromium and Brave browser fixture tests completed. Two public-search tests were skipped because `JARVIS_TEST_PUBLIC_SEARCH` was unset; the live SMTC test was skipped because `JARVIS_TEST_LIVE_SMTC` was unset. The process also printed `JARVIS metrics errors: 10`; prior instrumented runs traced these to deliberate metrics failure-injection tests.
