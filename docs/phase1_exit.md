# Phase 1 exit report

## YouTube matrix

Run: `phase1-matrix-20261109-020333-980236`. Tasks were run sequentially with a five-second pause, each in a fresh process. Outcomes are logged outcomes, not correctness grades. Quota figures are estimates from application logs, not verified provider consumption.

| # | Request | Tools called | Logged outcome | LLM calls | Estimated quota units | Answer preview (first 200 characters) | Correct? (Kush) |
|---:|---|---|---|---:|---:|---|---|
| 1 | Open the @BeastBoyShub YouTube channel in Brave. | `youtube_open_channel` | success | 1 | 1 | Opened in Brave. |  |
| 2 | Open the @NASA YouTube channel in Brave. | `youtube_open_channel` | success | 1 | 1 | Opened in Brave. |  |
| 3 | Open the @mkbhd YouTube channel in Brave. | `youtube_open_channel` | success | 1 | 1 | Opened in Brave. |  |
| 4 | Inspect YouTube https://www.youtube.com/watch?v=jNQXAC9IVRw | `youtube_inspect` | success | 0 | 1 | YouTube video metadata https://www.youtube.com/watch?v=jNQXAC9IVRw Title: Me at the zoo Channel: jawed Channel ID: UC4QobU6STFB0P71PMvOGN5A Published: 2005-04-24T03:31:52Z Duration: PT19S Captions ind |  |
| 5 | Inspect YouTube https://www.youtube.com/watch?v=9bZkp7q19f0 | `youtube_inspect` | success | 0 | 1 | YouTube video metadata https://www.youtube.com/watch?v=9bZkp7q19f0 Title: PSY - GANGNAM STYLE(강남스타일) M/V Channel: officialpsy Channel ID: UCrDkAvwZum-UTjHmzDI2iIw Published: 2012-07-15T07:46:32Z Durat |  |
| 6 | Search YouTube for NASA Artemis mission updates. | `youtube_search` | success | 0 | 100 | YouTube search results 1. NASA unveils updated plans for Artemis missions (NBC News, 2026-10-24T02:09:10Z) — https://www.youtube.com/watch?v=LwbQV7JjR3Q    NASA just unveiled a detailed plan for the A |  |
| 7 | Find Python beginner tutorials on YouTube. | `youtube_search` | success | 0 | 100 | YouTube search results 1. Python Tutorial For Beginners in Hindi \| Complete Python Course 🔥 (CodeWithHarry, 2024-06-16T05:36:24Z) — https://www.youtube.com/watch?v=UrsmFxEIp5k    Exciting News! I've j |  |
| 8 | Open that YouTube channel. | none | success | 1 | unverified | Could you please specify which YouTube channel you would like me to open? |  |
| 9 | Open the @jarvis-nonexistent-channel-973640159284 YouTube channel in Brave. | `youtube_open_channel` | failed | 1 | 1 | I couldn't complete the youtube_open_channel request: YouTube API returned invalid data |  |
| 10 | Could you take me to the YouTube page for @Kurzgesagt using Brave? | `youtube_open_channel` | success | 1 | 1 | Opened in Brave. |  |

**2026-11-09, task 9:** The channel-not-found fix landed after the matrix run. The runner cannot select a single task, so the matrix was not rerun. A separate live rerun through channel resolution returned `not_found: Channel not found: @jarvis-nonexistent-channel-973640159284`.

**Exit gate: PENDING — no correctness marks supplied.** Calculate PASS only when Kush marks at least 8 of these 10 correct and every failing task has a documented cause. Otherwise, after all marks and failure causes are available, the gate is FAIL. Do not count a logged success as a correctness mark.

### Logged failures and remaining causes

- Task 9: `youtube_open_channel` failed with `YouTube API returned invalid data`. A later reproduction returned HTTP 200 with no `items` and `pageInfo.totalResults` of 0; the channel-list validator rejected the missing field. The original matrix response body is unverified. The channel-not-found fix was made after that run.
- Any other task Kush marks incorrect: cause **unverified** until investigated and documented.

## Research batch: informational only

Batch `research-20261109-014514`. Domains below are from `open_url` tool-call arguments, including failed attempts; they do not prove the domain was successfully read. This research section is not part of the YouTube exit gate.

| # | Prompt | Domains opened or attempted | Official source? (Kush) |
|---:|---|---|---|
| 1 | Research three AI companies, visit their websites, compare their products, save a report. | `www.g2.com` |  |
| 2 | Research three electric vehicle makers, visit their websites, compare their vehicles, save a report. | `vehicletradeus.com` |  |
| 3 | Research three cloud storage providers, visit their websites, compare their products, save a report. | `toolradar.com` |  |
| 4 | Research two Python web frameworks and compare their official documentation. | `generalistprogrammer.com` |  |
| 5 | Research three renewable energy sources and compare their advantages and limitations. | `greenfieldesg.com` |  |
| 6 | Research recent guidance on password managers using official sources. | `bellatorcyber.com` |  |
| 7 | Research two space agencies and compare their current missions. | `starliner.net` |  |
| 8 | Research three open source databases and compare their documentation. | `codingjournal.dev` |  |
| 9 | Research one public museum and summarize its visitor information. | `planetwhitley.com` |  |
| 10 | Research something interesting. | `www.jameswebbdiscovery.com` |  |
| 11 | Research the best one. | `www.pcmag.com` |  |
| 12 | Research https://nonexistent.invalid/ and explain its published pricing. | `nonexistent.invalid` |  |

### Observations

- Source selection used third-party pages for the prompts asking for official sources or company websites (tasks 1, 3, 4, and 9).
- Task 5 conflated “solar wind” with wind energy.
- The vague prompts in tasks 10 and 11 were answered rather than clarified.
- Task 8 stopped at the navigation limit; its answer did not resolve the objectives.
- Task 1 made repeated requests to G2 that returned HTTP 403. The per-domain, per-task refusal after the first HTTP 403 is now implemented and tested.

## Fixes

- The browser guard allows one matching repeat interception before a navigation commits or fails, without changing allowed origins. The underlying cause of the repeated Chromium interception remains unverified.
- HTTP 403 and 429 responses and the specified challenge title stop further `open_url` navigation to that domain in the same task.
- Research task outcomes use the structured stop reason and objective coverage: unresolved or stopped work is failed, or partial when at least one objective is supported.

## Deferred

- **First Phase 2 item: source selection.** Acceptance test: the three-companies research prompt cites each company’s own domain.
- Gemini prompt-component breakdown.
- The November 5–6 request spike: unexplained.
- The cause of repeated Chromium interception: unverified.
- Correctness grading of the YouTube matrix is reserved for Kush.
