# Unified context implementation roadmap

Status: **proposed, awaiting design review**. This is a sequence of small reviewable changes, not permission to start implementation or Phase 2. No existing ledger or gate is updated. Each phase should ship only after its own tests and acceptance checks; use fake providers and controlled fixtures by default, then record optional live evidence separately.

## Phase 1 — Conversation-owned foundation

- **Files:** `app/session.py`, `app/orchestrator.py`, new small in-memory entity/reference module if needed; focused tests. Reuse `ConversationState`, current pending clarification, `ToolRegistry`, and injected clock patterns. Do not add a parallel session manager.
- **Change:** define typed entity/provenance and result-set records, owner UUID, bounded storage, explicit lifecycle, and a registry API that has no tool-execution powers. Keep operational state in existing domain objects and pending action separate.
- **Migration:** in-memory only; no SQLite schema migration or data import. Preserve existing public constructors and behavior during transition.
- **Risk:** accidental sharing across instances, unbounded storage, sensitive data in history. Add bounded fields, isolation checks, redaction and expiry.
- **Unit tests:** owner isolation; bounds; explicit IDs preserve case; clock-driven expiration; reset; no reference can grant authorization; failure/partial result behavior.
- **Integration tests:** two independently constructed conversations, independent domain contexts and fake-provider turns; provider switch does not duplicate a completed side effect.
- **Acceptance:** A's registered entity cannot be resolved in B; no new persistence or change to existing tool security.

## Phase 2 — Register successful outcomes

- **Files:** orchestration/registry outcome boundary, domain adapters for filesystem, browser and YouTube, relevant tests. Reuse `ToolExecutionResult` and audit/request IDs.
- **Change:** one result-to-entity registration path, with explicit per-tool adapters; distinguish observation, attempted launch, successful navigation, and confirmed playback. Preserve result-set ordering, domain, ID, source tool, request ID and timestamp.
- **Migration:** adapt existing `YouTubeState.last_videos` and filesystem state through a temporary compatibility bridge; define one authoritative owner for each fact, and remove the bridge only after parity tests.
- **Risk:** false registration on failed, ambiguous or partial results; storing untrusted text or leaking private labels. Whitelist fields and limits, label provenance, and never promote model prose to an identifier.
- **Unit tests:** failed tool registers nothing; retries do not duplicate entities; multiple same-type entities remain distinct; metadata freshness is independent of reference freshness.
- **Integration tests:** successful channel/latest, file creation, observed search result and failure paths through actual registry with fixtures.
- **Acceptance:** every supported entity is traceable to a successful outcome; failed action and playback launch alone never become verified facts.

## Phase 3 — Deterministic cross-turn resolution

- **Files:** session/resolver module, orchestrator and pending clarification integration. Reuse `PathResolver`, `PendingClarification` and existing confirmation tokens.
- **Change:** explicit target precedence, typed/domain-scoped recency, provenance-aware freshness, deterministic ordinal and partial-label resolution, ambiguity and cancellation. Resume exact original action only after revalidation.
- **Migration:** keep existing reference aliases while adding an adapter; remove conflicting heuristics only with regression coverage.
- **Risk:** guessing a target, misclassifying a new subject, or replaying a side effect after provider fallback. Resolve only a unique candidate; ask otherwise; do not auto-retry mutations.
- **Unit tests:** `it`, `that`, explicit name overrides implicit target, two plausible videos, stale/expired references, cancel and unrelated request, pending choice versus ordinary entity lookup.
- **Integration tests:** choice over multiple turns, original arguments retained, policy confirmation still required, fallback/provider failure with no repeated call.
- **Acceptance:** a unique reference resumes the intended operation; ambiguous/stale references produce no tool side effect.

## Phase 4 — Browser result and page references

- **Files:** `app/browser_tools.py`, `app/browser_context.py`, `app/browser_research.py`, orchestration adapter and browser tests. Reuse current single controlled page, `BrowserNavigation`, URL validation and research budgets.
- **Change:** preserve a bounded, ordered snapshot only when actual search results have been observed; resolve “second result” against the exact snapshot; bind page references to a browser/page generation. Do not expose a normal user Brave tab as the controlled page.
- **Migration:** preserve existing search and research behavior; no new browser/page registry is implied. A back/forward capability is a separate reviewed change with its own guard design.
- **Risk:** search reordering, page close, untrusted links, stale grants and cross-origin navigation. Invalidate on close/navigation/expiry; route every open through existing checks.
- **Unit tests:** fixed rank, multiple result sets, explicit URL precedence, expiration, stale page, unobserved link, no-results and failure non-registration.
- **Integration tests:** controlled fixture search → second result → summarize; page closes before selection; denied origin and redirect remain denied; run real Chromium fixture suite.
- **Acceptance:** the second result is the second actually observed in the bound set; no result or stale page causes clarification, never guessed navigation.

## Phase 5 — YouTube channel and video references

- **Files:** `app/youtube/state.py`, `app/youtube/tools.py`, `app/youtube_tools.py`, `app/youtube/media_tools.py`, `app/orchestrator.py`, API and integration tests. Reuse `YouTubeAPI`, current channel and latest-ID storage, safe launcher and SMTC verification.
- **Change:** register channel and video IDs from successful API outcomes; route “likes/duration of it” to a fresh metadata call for the resolved API video, without SMTC. Reserve SMTC for actual playback/session requests. Preserve unconfirmed provenance of title/channel matches. Handle ambiguity by asking.
- **Migration:** bridge existing `(video_id, title)` tuples to the new record; preserve ten-turn behavior until a reviewed replacement is deployed. Cache metadata separately from entity identity.
- **Risk:** stale statistics, incorrect matching between API and SMTC, quota usage, accidentally controlling playback. Verify canonical IDs and provenance; no pause/resume/seek on metadata requests.
- **Unit tests:** explicit video overrides last video; multiple recent videos ask; unavailable API/missing likes; no false entity on failed API; no SMTC or controls for ID metadata; cached data refresh policy.
- **Integration tests:** BeastBoyShub → latest → likes → duration → play same ID, with a fake API and launcher; separate live run only after verifying external setup. Test video IDs that start with `-` at every validation/argv boundary. Investigate the existing launcher rejection without weakening option-injection defenses. Test installed-app launch limitation separately.
- **Acceptance:** likes and duration are retrieved for the exact recorded ID; playback is reported separately from launch; no claim that the installed app opened a requested video without proof.

## Phase 6 — Filesystem reference integration

- **Files:** `app/filesystem_context.py`, `app/path_resolver.py`, `app/filesystem_tools.py`, session/orchestrator and filesystem tests. Reuse existing boundary, current directory, recent path tracking and confirmation policy.
- **Change:** connect successful file/directory observations to the shared index; resolve “inside it” and “previous file” with clear rank and kind; adapt real ambiguity errors to pending candidates without replacing path security.
- **Migration:** preserve existing phrase aliases and state fields during a measured bridge; keep one source of truth for cwd and boundary.
- **Risk:** TOCTOU, wrong kind, deleted/replaced path, or stale selection authorizing a destructive action. Re-resolve through the boundary and preserve confirmation requirements.
- **Unit tests:** explicit path overrides implicit, same basename in two directories, multiple recent files, created folder, deleted/replaced paths, boundary escape and stale choice.
- **Integration tests:** create folder → create file inside → previous file; ambiguous file → second option; confirmation-required delete remains confirmed and scoped.
- **Acceptance:** requested operations use the selected, currently validated path; ambiguous or changed paths never cause an incorrect write/delete.

## Phase 7 — Lifecycle, isolation and cleanup

- **Files:** session lifecycle, adapters, tests and documentation; existing SQLite only if a later, separately approved persistence requirement warrants it.
- **Change:** implement agreed expiry/eviction, browser close invalidation, conversation teardown and clear/new-subject semantics. Document what restarts do. Audit owner checks at each entry point.
- **Migration:** no backend migration for ephemeral state. If persistence is later approved, design privacy, schema migration, retention, deletion and recovery first; never serialize live page handles or grants.
- **Risk:** global SMTC sessions crossing conversation boundaries, resurrected expired actions, stale links, or retained private content.
- **Unit tests:** injected-clock expiry, cleanup, replacement and bounded cache; pending choice versus entity freshness; no leak across conversation IDs.
- **Integration tests:** independent conversations, provider fallback while pending, app restart with empty ephemeral context, browser close/reopen, API failure, destructive stale reference; full default and real-browser suites.
- **Acceptance:** expired/cancelled state cannot execute; a restart does not falsely restore context; independent conversations cannot inherit references; close and policy controls remain intact.

## Release gates and manual checks

For each phase, report changed behavior, evidence, failures, remaining items and the exact tested configuration. Do not mark roadmap ledger rows or the Phase 1 gate from a fake test. Use the existing environment flags for opt-in Chromium and SMTC tests, and state every skip reason. The final acceptance set should cover the five user scenarios in [the design](UNIFIED_CONTEXT_DESIGN.md), both success and stale/failure cases, plus the logged leading-hyphen video ID. Any live run must distinguish API metadata, app/process launch, controlled page navigation and actual playback confirmation.
