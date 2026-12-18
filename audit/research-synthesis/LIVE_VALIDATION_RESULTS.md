# Live Git research validation

The original [Git assignment](../../tests/data/git_research_assignment.txt) ran through the normal JARVIS CLI and configured Gemini `gemini-3.5-flash-lite` with real Playwright Chromium. Provider fallback was disabled. Each fresh run used an isolated temporary workspace. The harness captured sanitized validation metadata and independently checked the report file. JARVIS did not execute Git commands.

## Original run and pre-fix replay

- Original task `de9e543f-cdc0-4dcd-89c9-fec2398cf135`. Three searches, four opened and accepted articles, three stage statuses marked complete and thirteen iterations left. Two nonempty synthesis responses failed. The last failure was an uninspected URL string under the old exact-URL rule. No report write or read occurred. The first rejection was overwritten.
- Instrumented pre-fix replay `2fae8a6c-e113-457e-8099-d6c4f3aad365`. The first reply contained 4,920 characters with zero uninspected URLs, so it failed structure validation. The second had 5,076 characters and five URL strings on the Git documentation host outside the approved set. The replay confirms two failures in a single turn can have different causes. Raw rejected response content and URLs were not retained.

## Fixed build

Task `bd757702-3a92-402f-b059-668af0a78cd0` completed in 18.38 seconds. It executed three searches, opened and extracted three distinct official Git manual pages, accepted all three and marked all three stages complete. Gemini made one planning call and one synthesis call. Synthesis accepted four requirement-specific findings in the first attempt, including different passages for `git diff` and `git diff --staged`. The report contained the requested seven sections and three worked examples. The tool audit showed successful `create_file` and `read_file`. The saved report measured 2,835 bytes with SHA-256 `2366a31760622e6065bf2fc5e2f73cd63400e11b5b2d839b9a05db0641aa963d`.

A separate cold run, `3b725886-42b6-4528-8dd9-59c9f8fa5dcb`, also saved and verified the report. It opened four pages after three searches. Different live search results explain the observed variation in article counts.

The final command-matching change also excluded a similarly worded filesystem comparison using `--no-index`. Task `4df3a198-a2b1-4957-991c-783af14e8ddc` ran four searches, opened five pages and accepted three after rejecting two results without qualifying excerpts. On synthesis attempt one, the runtime recorded `unsupported_claim` and `missing_requirement` for the plain diff finding. Attempt two used the same packet and passed. There were no browser calls between synthesis attempts. The assembled report cited the manual's separate entries for the default and staged forms. JARVIS saved and independently verified it. The file measured 3,018 bytes, with SHA-256 `8e6537d38c95469b47e835b1710a8e589f6b2b7f39e83970a08809e6ce38610b`. [Git diff manual](https://git-scm.com/docs/git-diff)

## Live checkpoint recovery

An intermediate patched run gathered three pages and saved the checkpoint, but a remaining “and Source Register” parsing issue kept the output partial. After fixing that heading in the parser, a new CLI process retried the original prompt in the same temporary workspace. Task `f1f08194-a9a3-4e43-93f3-3fa124a30629` restored all three completed stages and accepted sources. It ran zero searches, opens or extractions and made one Gemini synthesis call. Its only tools were the report creation and independent readback. The saved report measured 2,908 bytes, and the run took 1.64 seconds.

A separate final-build run collected evidence with the live provider and browser, then the harness deliberately interrupted it just before synthesis. The checkpoint existed and the report file did not. The next CLI process resumed task `3568b8f7-05ab-41e0-855b-be5f79e87e3c`, reused three inspected sources, made one real Gemini call and used no browser tools. It created and read back the file in 1.67 seconds. The harness injected only the interruption.

Provider failure injection, forced malformed output and synthetic readback corruption were checked in fixtures. The live runs verify actual provider, browser, checkpoint and filesystem behavior on this Git prompt. They do not establish that arbitrary technical comparisons support a complete report.
