# Unified conversation context — proposed design

Status: **proposal for review, not implemented**. This design builds on the existing `ConversationState`, `FilesystemContext`, `BrowserContext`, `YouTubeState`, registry, policy engine and browser guard. It adds no vector database, RAG, persistence backend, new browser permission or implicit authorization.

## Separation of responsibilities

| Layer | Proposed responsibility | Existing anchor |
|---|---|---|
| Conversation owner | Own a `conversation_id`, bounded interaction references, one pending-action slot, active entities and the domain instances for one conversation. | Extend [`ConversationState`](../app/session.py); avoid a second session manager. |
| Operational domain state | Keep current cwd and filesystem boundary; controlled page/backend and origin guard; YouTube API/SMTC adapters and existing channel state. | Reuse [`FilesystemContext`](../app/filesystem_context.py), [`BrowserContext`](../app/browser_context.py), [`YouTubeState`](../app/youtube/state.py). |
| Entity index | Store compact, typed references to successful, observed results, their provenance and freshness; do not own page objects or playback sessions. | New small in-memory entity registry, owned by the conversation; not a duplicate filesystem or browser manager. |
| Reference resolver | Resolve an explicit ID/name first, then a scoped prior reference; return resolved, ambiguous, missing or stale with reason. It never calls a tool. | Reuse existing deterministic path and pending-candidate logic where applicable. |
| Pending action | Hold the original intent, exact validated arguments, unresolved slots, candidates and request correlation until resolved/cancelled/expired. | Evolve `PendingClarification`; keep approval `PendingConfirmation` separate. |
| Tool execution | Validate inputs and execute through `ToolRegistry`, policy, confirmations, filesystem boundary, browser grants and budgets; record outcomes. | Existing registry and adapters. |

```mermaid
flowchart LR
    U[User turn] --> O[Orchestrator]
    O --> P[Pending action]
    O --> R[Reference resolver]
    R --> E[Conversation entity index]
    E --> Y[YouTube references]
    E --> F[Filesystem references]
    E --> W[Browser references]
    O --> T[Existing tool registry and policy]
    T --> D[Domain adapters and live operational state]
    D --> V[Validated tool outcome]
    V --> E
    V --> O
```

`ConversationState` remains the ownership boundary. A future service hosting multiple conversations must allocate a distinct state and domain context per conversation and check ownership at all entry points. A Windows SMTC session is OS-wide and is not made private by a conversation ID: selection must be revalidated and its global scope disclosed. No process handle, Playwright page, SMTC object, credential, transcript body or authorization grant is stored in the entity index.

## Entity record and registration

Suggested minimum record, expressed as a design contract rather than a required class layout:

```text
EntityRef: entity_id, conversation_id, domain, kind, canonical_id,
           label, provenance {tool_name, request_id, observed_at, source_id},
           bounded metadata, lifecycle {fresh_until, status}, relationships,
           optional presentation {result_set_id, rank}
```

- Use canonical IDs appropriate to each domain: YouTube video/channel IDs; validated absolute filesystem paths plus boundary identity; and browser observed URLs/page generation IDs. Keep IDs opaque and preserve case. A browser URL is a reference, not a grant.
- Record source tool, request ID and observation time; distinguish an API ID from a title/channel guess, requested launch, confirmed playback and user-supplied evidence. A search-based title/channel match remains **unconfirmed**.
- Register after a successful, validated result, at one orchestration/registry outcome boundary. Each domain adapter converts a known result shape into entity records; unknown or failed results register nothing. Explicitly distinguish partial results and observations from action completion. Do not use LLM prose as the source of an identifier.
- A search result set is an immutable ordered snapshot with its own ID, result ranks and query, captured only from actual returned/observed results. Do not renumber silently after a refresh. Revalidate a selected URL and use the existing navigation workflow.
- Video metadata is a snapshot, not necessarily current likes/views. On a current-stat request, use the resolved video ID for a fresh API query under the existing quota/deadline budget; record the new observation. Do not use SMTC to identify a video that is already known from the API.
- Bound labels, metadata and count; do not persist arbitrary page content. Store a reference to an excerpt only when the feature already has evidence/retention rules and an explicit need.

```mermaid
sequenceDiagram
    participant U as User
    participant O as Orchestrator
    participant R as Resolver
    participant T as Registry and domain tool
    participant E as Entity index
    U->>O: What's his latest video?
    O->>R: Resolve channel in this conversation
    R->>E: Find current eligible channel
    E-->>R: Channel ID + provenance
    R-->>O: Resolved channel
    O->>T: Fetch latest through existing API tool
    T-->>O: Verified API result or failure
    O->>E: Register video ID only on valid success
    U->>O: How many likes does it have?
    O->>R: Resolve recent video, not SMTC session
    R-->>O: Same video ID + provenance
    O->>T: Fetch current metadata for that ID
    T-->>U: Likes or honest API error
```

## Resolution and pending-action lifecycle

1. Parse the user's requested operation and explicit target. An explicit ID, URL, path or uniquely named candidate overrides implicit recency; never substitute an old “it” for an explicit new entity. Validate input before interpreting it.
2. If a non-expired pending action exists, handle cancellation or an explicit subject change first. Match only its offered candidates deterministically (exact ID/name, ordinal in the original candidate set, then unique meaningful partial label). An ambiguous or unmatched answer preserves the pending action and asks a narrower question. Do not treat arbitrary new requests as consent.
3. Otherwise select the relevant **domain and type** from the request and its immediately preceding established subject. Prefer a unique, fresh entity linked to that subject. `latest video` links to its channel; `it` after a video-details turn remains that video. Playback-target intent such as “pause what is playing” is a separate SMTC selection path.
4. If one candidate is not justified, ask and save a pending action containing the original operation, validated arguments, missing slot, candidate IDs and labels, conversation/request IDs, creation/expiry, and workflow stage. Preserve provenance and the exact ordered choice set. Do not regenerate candidates or silently pick one.
5. Before a state-changing action, recheck ownership, expiry, candidate identity, operation authorization, existence and current operational conditions. A changed title/session, closed page, changed filesystem target, revoked grant or unknown identity must fail closed or require renewed clarification. A pending selection is not approval for a separately confirmation-required action; use the existing confirmation flow.
6. Clear pending state on completed action, explicit cancellation, explicit new subject under the defined policy, or expiry. On transient failure, return the actual error and either retain a retryable pending action with explicit user choice or clear it according to a documented policy; do not retry side effects implicitly. Provider failover must carry context, not replay completed actions.

```mermaid
stateDiagram-v2
    [*] --> Active
    Active --> AwaitingChoice: ambiguous reference
    AwaitingChoice --> AwaitingChoice: ambiguous or no match
    AwaitingChoice --> Revalidate: unique selection
    Revalidate --> Executing: valid and authorized
    Revalidate --> AwaitingChoice: changed or stale
    Executing --> Active: completion / explicit failure policy
    AwaitingChoice --> Active: cancel / expiry / explicit new request
```

## Proposed lifetimes and cleanup

These are reviewable defaults, not claims about the current implementation. Use an injected clock and limits so tests do not depend on wall time.

| Item | Proposed scope and default | Invalidate / recheck |
|---|---|---|
| Pending choice | Per conversation; 10 minutes, configurable. | Cancel, expire, explicit subject change, session identity change; confirm side effects separately. |
| Recent entities | Per conversation; bounded count and turn horizon (initial proposal: 50 entities, 20 turns). | Explicit target supersedes implicit recency; reject stale or ambiguous references. |
| Search result set | Same controlled browser session and conversation; short TTL and fixed rank snapshot (initial proposal: 10 minutes). | Page/search replacement, tab or browser close, result-set expiry; selected URL still goes through guard. |
| Page reference | While the associated controlled page generation exists. | Navigation replaces current-page identity; close/disconnect invalidates handle references. Stored URL alone is not authorization. |
| YouTube video/channel | Session-local reference with canonical ID and observed timestamp; suggested 20-turn reference horizon. | Revalidate current API metadata for fresh statistics; do not infer playback from ID. |
| Filesystem reference | Session-local bounded references; paths must exist where required. | Re-resolve through boundary at action time; recheck file identity and ask if it changed for consequential operations. |
| SMTC snapshot | Read fresh for each status/control and again after accepted control. | Session, title, capability or playback state changes; never persist a capability as authorization. |

Expiration should mark or remove references deterministically, with a reason suitable for asking again. Avoid a background process for this phase. On CLI shutdown, close browser resources and discard ephemeral entity/pending state. Restart behavior remains empty unless a separately reviewed persistence design is adopted; existing SQLite is sufficient for a future opt-in structured store but is not currently used for it.

## Scenario contracts

| Scenario | Proposed behavior and condition |
|---|---|
| BeastBoyShub → latest → likes → duration | Register the channel then API video ID; subsequent metadata requests resolve that ID and call the API, without consulting SMTC or changing playback. Refresh statistics under quota. |
| Play that video | Resolve the same ID and invoke the existing safe playback workflow after validation; separately resolve the currently rejected leading-`-` ID case and installed-app URL-launch limitation. Report launch and playback verification separately. |
| Search React hooks → second result → summarize | Store an ordered result snapshot from actually observed results; select rank two, validate and navigate via existing grant checks, then read the current controlled page. No result-set match means ask. |
| Go back | Requires a separately reviewed browser navigation capability; the current API has no back tool. Any future implementation must preserve origin and network checks. |
| Create reports → create file inside it → previous file | Link a successful directory creation to the existing filesystem context; resolve `inside it` uniquely, then use the boundary for the file operation. Ask if multiple file references are plausible. |
| Pause → Brave | Keep the pending pause separate from video entity resolution. Recheck that Brave is the selected session and the title/state has not changed; execute only the original pause. |
| Conversation B asks “it” after A retrieved a video | B has a different owner/index and must ask; it must not consult A's entities. Global SMTC may still expose shared sessions and must be treated separately. |

## Alternatives and open decisions

Do not replace the domain contexts with one undifferentiated dictionary. A shared, typed reference index avoids duplicating operational managers while allowing cross-domain orchestration. Decide the exact turn horizon and whether explicit old IDs should be retained longer; decide whether multiple conversations may share an actual browser process, and how user-directed switching works. Choose a policy for sensitive labels and safe audit redaction before exposing entity metadata to models. A future PlayQueue is an optional domain feature, not a prerequisite for storing a video reference; playlist navigation and playback queues must not be implied by this design.
