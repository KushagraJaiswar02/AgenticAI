# JARVIS: Roadmap and Ledger

Baseline: repo at commit `33042ee` (7 Nov 2026). Ledger created 9 Nov 2026.
Drop this in `docs/` next to `ROADMAP.md`. `ROADMAP.md` stays the version-by-version spec; this file is the working checklist.

## How to use this

Status values: `TODO`, `DOING`, `DONE`, `BLOCKED`, `PARKED`.

Rule: a row only becomes `DONE` when its "Done when" condition has actually been seen, ideally in a live run or a test, not assumed. This is the same "verify before reporting" rule JARVIS follows. Put the date and a one-line evidence note in the last column.

Estimates are rough guesses in sessions (one session is a focused 3 hour block). Re-estimate after Phase 0, when we know your real pace.

---

## Snapshot: where things stand

| Area | State | Evidence |
|---|---|---|
| Provider layer (Gemini, OpenRouter, Groq, Ollama), failover, model routing | Built | `ROADMAP.md`, provider files in `app/` |
| Tool system, policy engine, confirmation tokens, audit | Built | `ROADMAP.md` V0.2/V0.4 safety |
| Filesystem tools and boundary | Built | `filesystem_*.py` |
| Browser research (targeted extraction, multi-page, injection defense) | Built, partly live-verified | `ROADMAP.md` Browser Milestone 1 |
| Browser interaction (click, type, scroll, wait, back/forward/reload) | Not built | no click/fill code in `browser_context.py` or `browser_tools.py` |
| YouTube research (API search, inspect, compare, supplied transcripts) | Built, not verified end to end | `youtube_*.py`, about 800 lines |
| YouTube playback via browser | Not built; blocked by origin-grant bug | |
| Multi-step execution and step ledger (V0.5) | Not built | |
| Persistent memory (V0.3) | Documented, mostly not built | `database.py` is 49 lines; no ChromaDB in `app/` or `requirements.txt` |
| Windows GUI automation (pywinauto) | Documented, not built | not in `requirements.txt` |
| Voice, background tasks | Not built | |

Note: `ROADMAP.md` lists ChromaDB semantic memory and pywinauto under V0.3/V0.4 as if planned-and-present. Neither exists in the code. Treat both as not started.

---

## Phase 0: Unblock the browser (about 1 session)

Why first: nothing in YouTube playback works until `open_browser` then `open_url` stops failing with "no committed origin grant".

| ID | Task | Done when | Status | Date / evidence |
|---|---|---|---|---|
| 0.1 | Add a temporary debug log at the top of `_check_document` (request URL, parsed path, `_pending_path`, `redirect_from`, `_redirect_from`, `page.url`, `_origin`) | Log line prints on a failing run | TODO | |
| 0.2 | Reproduce "open beastboyshub's channel" and capture the log | You have the exact values at the failing request | TODO | |
| 0.3 | Name the root cause (initial-path mismatch vs stray second document request vs `about:blank` origin parse) | One sentence, backed by the log | TODO | |
| 0.4 | Fix the cause without loosening origin-grant rules (A3.1/A3.2) | Fix merged; no existing safety test edited to pass | TODO | |
| 0.5 | Add a regression test reproducing the cause | Test fails on old code, passes on new | TODO | |
| 0.6 | Remove the debug log | Diff shows it gone | TODO | |
| 0.7 | Live check: open a YouTube channel URL end to end | `status: navigated` for a real channel | TODO | |

---

## Phase 1: YouTube (about 4 to 5 sessions)

Boundary: **research uses the API, playback uses the browser.** Uploading, editing and publishing are out of scope (see Parked).

| ID | Task | Done when | Status | Date / evidence |
|---|---|---|---|---|
| 1.1 | Live end-to-end verification of the existing research flow: search, inspect, compare two videos, summarize a user-supplied transcript | 4 real queries run with a real API key; results and citations are correct; quota counter behaves | TODO | |
| 1.2 | Browser interaction primitives: `click`, `type`, `scroll`, `wait_for`, plus `back`, `forward`, `reload` | Each primitive works on a controlled fixture page and goes through the same origin-grant and budget checks | TODO | |
| 1.3 | Channel resolution: "X's channel" becomes a verified channel URL (use `youtube_identity.py` and the API, not guessing) | Ambiguous names return candidates instead of picking one silently | TODO | |
| 1.4 | Latest video: fetch a channel's latest upload via API, open it in the browser | Opened URL matches the API's newest video ID | TODO | |
| 1.5 | Play and verify: press play if needed, then check player state | Playback confirmed by evidence (not paused, current time advancing); failure is reported honestly | TODO | |
| 1.6 | Playlist open and next-video | Requested playlist is the one open; next advances to the expected item | TODO | |
| 1.7 | Live eval set of 10 real commands you would actually say | 8 of 10 pass with correct verification messages; failures are logged with cause | TODO | |

---

## Phase 2: Multi-step execution, V0.5 (about 3 to 4 sessions)

Why here: once YouTube and browser tools exist, the next gain is chaining them without restarting on every failure.

| ID | Task | Done when | Status | Date / evidence |
|---|---|---|---|---|
| 2.1 | Task state model: goal, steps, current step, observations, blockers | State object exists and is unit tested | TODO | |
| 2.2 | Step ledger owned by the orchestrator | Every tool call is recorded against a step | TODO | |
| 2.3 | Pass verified outputs between steps; never pass assumptions as facts | Step 2 receives step 1's recorded result, not a re-derived guess | TODO | |
| 2.4 | Bounded retry, re-plan, or ask-the-user on failure | A forced failure triggers exactly one defined recovery path | TODO | |
| 2.5 | Completion check against the original request | Final answer lists what was done and what was not | TODO | |
| 2.6 | Chain test: "find X's latest video, open it, save its title and URL to a file" | Passes live; file contents match | TODO | |

---

## Phase 3: Memory, V0.3 (about 3 to 4 sessions)

Reality check first: the docs describe this, the code does not contain it.

| ID | Task | Done when | Status | Date / evidence |
|---|---|---|---|---|
| 3.1 | Audit what exists (`database.py`, DB docs, any tables) | Written list of what works vs what is only documented | TODO | |
| 3.2 | Structured memory in SQLite: remember, recall, update, delete tools, with confirmation for deletes | Round trip works across a restart | TODO | |
| 3.3 | Decide the semantic store. Constraint: 8 GB RAM, 4 GB VRAM, Ollama already using it. Options: ChromaDB, or SQLite FTS first and embeddings later | Decision written in `DECISIONS.md` with the reason | TODO | |
| 3.4 | Retrieval plus context injection with a size budget | A remembered fact changes an answer; unrelated memories are not injected | TODO | |
| 3.5 | Persistent user preferences | Preference set in one session applies in the next | TODO | |

---

## Phase 4: Browser hardening (about 3 sessions)

| ID | Task | Done when | Status | Date / evidence |
|---|---|---|---|---|
| 4.1 | Cross-site search-result discovery | A search objective finds and reads sources the user never supplied | TODO | |
| 4.2 | Dynamic pages, stale selectors, recoverable failures | Fixture tests for each failure type | TODO | |
| 4.3 | Claim-to-evidence verification | Each claim in a research answer maps to a stored source excerpt | TODO | |
| 4.4 | Live research round trip on OpenRouter and Groq (only Gemini is covered today) | One passing live run per provider | TODO | |
| 4.5 | Sync `ROADMAP.md` and `BROWSER_AUTOMATION_ROADMAP.md` with reality | No doc item contradicts the code | TODO | |

---

## Phase 5: Later, in this order

| ID | Task | Done when | Status | Date / evidence |
|---|---|---|---|---|
| 5.1 | Tool-enabled conversation handoff between providers (decide whether it is worth doing; browser-synthesis recovery already covers the common case) | Decision recorded; if yes, a mid-conversation failover completes without repeating actions | TODO | |
| 5.2 | Windows GUI automation with pywinauto (not yet a dependency) | One allowlisted app controlled with confirmation | TODO | |
| 5.3 | Push-to-talk voice: STT then TTS, no wake word | Spoken request produces a spoken answer | TODO | |
| 5.4 | Scheduled and background tasks, reminders | A reminder fires with the app idle | TODO | |

---

## Parked or open decisions

| Item | Status | Note |
|---|---|---|
| YouTube upload, editing, publishing | PARKED | Not tied to how you use YouTube; revisit only if that changes |
| Wake word, screen vision, more local models | PARKED | Not needed for any phase above |
| Personality layer | TODO (needs definition) | No spec exists. Write what it should actually change in behavior, then give it a phase or drop it |

---

## Changelog

| Date | Change |
|---|---|
| 9 Nov 2026 | Ledger created from repo audit at `33042ee` |