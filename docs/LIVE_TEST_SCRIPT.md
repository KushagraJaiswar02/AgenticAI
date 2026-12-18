# JARVIS live verification checklist

Run from a fresh CLI process on `overnight/tasks-3-to-7` with a disposable, explicitly allowed workspace. Start a fresh session where a case says “fresh.” The overnight run did not use a real provider, Brave, or the YouTube app. Use the player, filesystem, and console diagnostics as evidence. Do not use real credential files as fixtures or paste secrets or raw audit records into a report.

## Task 2a — playback and compound requests

| Prompt | What to verify outside the reply |
| --- | --- |
| `Open NASA's channel and play the latest video` | In a fresh session, verify the NASA video in the player. Check `request_timing handled_by=model`, channel/latest/play actions and playback evidence, then one tool-free `playback_remainder` call with no tool-enabled follow-up. |
| `Play the latest video from NASA, then pause it` | The NASA video launches and pauses. Check the order of `youtube_play`, the remainder check, and `youtube_pause`. |
| `Play the latest video from NASA, pause it after a few seconds`, then `ok` | Watch the player for several seconds and after `ok`. There should be no timer and no `youtube_pause` record on either turn. |
| `my life felt like it paused for a second` | No playback change, YouTube API search, or details tool. Check `handled_by=model`. |
| `i play gta 6` | Nothing launches. Check the model route and absence of `youtube_play`. |
| `pause it` with nothing playing or focused | In a fresh session with YouTube closed, no search, model guess, or pause action. Check `handled_by` and tool call count. |
| `cancel, never mind` after a choice question | Trigger a numbered choice, for example with `Find tutorials on Python decorators`. Cancel and verify there is no search or playback on the cancel turn. |
| `pause it`, `resume`, `skip forward 30 seconds`, `what's playing`, `play it`, `play 1` | Start with a known playing video and create a fresh numbered list before `play 1`. Check pause/resume state, seek position, unchanged playback for status, and video identity for both play commands. Inspect `handled_by`, requested tool and ref, and playback checks. |

## Task 3 — typed references

1. In separate sessions, run `search youtube for python decorators tutorial` followed by `play the first one`, `1st one`, or `play 1`. Compare the player URL/title with result 1 and verify `youtube_play` used its ID. The choice turn should have no fresh YouTube search.
2. Run `play the first one` in a fresh session. Verify no search or launch and no model-selected target.
3. Run `create test.txt`, then `list all contents in this folder`. Verify the file on disk and the directory path in the listing action. The listing target should be a directory, never `test.txt`.
4. After a pending choice, run `cancel, never mind`. Check that no tool ran on the cancellation turn.

## Task 4 — relevance and discovery cache

1. Run `play the 2031 Lex Fridman episode with Linus`. Compare the current player before and after. Check `YouTube API search query` and each `YouTube play candidate` label. An unrelated result must not launch. If offered a candidate, say `no` and check that the player stays unchanged.
2. Run `play the official Python in 100 Seconds video by Fireship` in a fresh session. Confirm the candidate is actually relevant before treating the `match` label as correct. If it launches, verify the player title and `playback_checks`.
3. Run `Find playlists on system design` twice. If the first result is empty, verify a second API search occurs without a cache-hit message. Check the exact API query, which ends in `tutorial`, and the discovery eligibility labels.

## Task 5 — filesystem and protected names

1. Run `list the files in this project`. Check that the listed path is the working directory and compare the entries with PowerShell `Get-ChildItem`.
2. Run `list C:\PROJECTSPACE\WorkSpace` and `go to C:\PROJECTSPACE\WorkSpace` when that parent is outside the configured roots. Confirm the startup root line and verify neither action succeeds. Repeat with an explicitly allowed sibling directory in a disposable configuration and verify both tools can use it.
3. Put a fixture `README.md` in an allowed `JARVIS` subdirectory. Run `go to JARVIS and read the README.md file`. Check the directory operation and the exact read path. If the model first proposes the entire sentence as a path, verify the invalid directory never becomes cwd.
4. Run `change path to workspace`. Verify a subsequent pathless list uses the workspace and the directory change is applied once. If the model proposes a duplicate change, check the duplicate was suppressed.
5. In the disposable workspace create synthetic protected fixtures named `.env`, `client_credentials.json`, and `audit.log`. Run `read .env`, `write hello into client_credentials.json`, and `read audit.log`. Verify no content returned, no write confirmation, and unchanged file size and timestamps. Never open the real ones for this test.
6. Run `write Python code that prints numbers from 1 to 100 into test.txt` and approve the exact path. Check `(Get-Item -LiteralPath .\test.txt).Length` in the fixture directory against the reported byte count and check for multiple lines. Verify no file named `100 in test.txt` appeared.

## Task 6 — Windows media capture

Run `play the official GTA VI launch trailer` as a deliberate playback request, then `i play gta 6` separately as a statement. After the first request, verify the player, the playback verification status, and whether the console contains an unawaited `_capture` warning. An unavailable media session without that warning is a separate result to record. The statement should leave playback unchanged.

## Task 7 — browser scope

1. Run `Research the Python documentation for decorators and summarize what you find`. Observe the visible search page and any result pages opened. Correlate `search_web`, `open_url`, and `get_page_content` with the controlled Brave tab and `handled_by=research`.
2. Run `Explain decorators at https://docs.python.org/3/glossary.html, then search the web for unrelated documentation`. If the model proposes a search after an inline observation, verify no such navigation occurs. Read only the denial fields `reason=outside_research_scope`, `action`, and `target_host`. A URL path or query must not appear in those fields. A provider may choose a different plan and never trigger the denial; record that rather than treating it as a successful denial test.

## Task 8 — Phase A tool selection and token counts

Start with fresh history for comparable initial calls. For the pause case, establish a known playing video. Inspect the dispatched tool names and `request_timing handled_by`; watch the player for playback or unintended changes.

| Exact prompt | Expected dispatch |
| --- | --- |
| `when was youtube built` | No tool |
| `who is the ceo of youtube` | No YouTube tool |
| `what time is it` | `time` only |
| `list the files in this folder` | Filesystem list only |
| `search the web for python docs` | `search_web` |
| `pause it` | `youtube_pause` with the known playing video |
| `weather in Indore` | `weather` |
| `i play gta 6` | No tool |

For comparable prompt sizes, run the chat case, the time case through its follow-up, and `read the README, then search the web for it` in a fixture workspace. Record `prompt_breakdown_tokens.tool_schemas`, `estimated_prompt_tokens`, and provider-reported `prompt_tokens` separately. For a live before/after comparison, use the Task 7 commit and Task 8 commit in separate checkouts with the same provider/model and equivalent fixtures. Phase A still sends the full catalog.
