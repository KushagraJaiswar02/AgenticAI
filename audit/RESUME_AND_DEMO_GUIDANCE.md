# Resume and demo guidance

## Project description

JARVIS is a Python terminal assistant that connects four model adapters to validated local tools, tracks references within a session and executes bounded web research with evidence collection. Its orchestrator can run successive tools and return partial results when some steps fail.

**What it can show today.** An offline provider-outage fallback, real temporary workspace actions with confirmation and readback, a scripted two-tool chain, public Brave search/extraction and multi-page Chromium research against a fixture. The YouTube APIs, playback verification, Windows media controls and OAuth rating paths are implemented and have fixture coverage. They were outside live verification for this audit.

**What distinguishes it from a chat wrapper.** A model returns structured tool calls. A separate registry validates and applies policy before touching disk, the OS or the browser. The application carries actual results and native call identity into a bounded loop. Research has objective tracking and evidence collection of its own.

**Agentic classification.** Describe it as a bounded tool-using agent prototype with a specialized research workflow. The research path chooses and inspects multiple sources within scope. The generic path has limited recovery and no durable planner, resumable jobs or general verification of task completion.

## Resume bullets supported by this audit

- Built a Python terminal assistant with four LLM adapters, provider-pinned tool continuations, tested initial failover and a local fallback for recognized tasks.
- Implemented a Pydantic tool registry for 38 capabilities, with workspace path checks, bound approvals and support for sequential tool calls. Verified real temporary-file creation, search and readback using scripted providers.
- Built a Playwright research workflow that navigates approved sources, extracts bounded page evidence and returns partial results when sources or providers fail. Verified public DuckDuckGo extraction and multi-page research on local Chromium fixtures.
- Added session-scoped file and media references, ambiguity handling, tool traces and provider timing/usage metrics. Validated the default regression lane with 919 passing tests in the audited snapshot.

For one or two bullets, combine the first with the third. “Tested initial failover” refers to adapter fixtures. “Live browser extraction” refers to a separately executed Brave registry smoke.

## Two-minute recording

Use disposable workspace data and a preflighted environment. Identify when the model is scripted so viewers can judge the evidence.

- **0:00–0:15.** Show the terminal and summarize the flow from user request to validated action. Use the architecture diagram for the distinction between model proposal, registry authorization and execution.
- **0:15–0:40.** Run the CLI with the deliberately unavailable local provider. Show the correct calculated result and the explicit outage for a general request. Briefly show the local fallback event.
- **0:40–1:10.** With a clean temporary directory, show a scripted create and independent readback, or search → read and the two actual tool events. Show one declined write against an existing benign fixture if rehearsal confirms the exact prompt. Use a fresh path on every recording because of S1.
- **1:10–1:40.** Show real Brave navigating a neutral public search, extracting text and reporting status. For repeatability use the passing multi-page local Chromium fixture with scoped outbound links. Use one browser path in the recording and keep the observed evidence visible.
- **1:40–2:00.** State the covered boundary and show the checks and one practical next step. The two-minute recording should avoid live OAuth account mutations, claimed phone/desktop automation, unstable media assumptions or unverified cloud paths.

After the release blockers are closed, replace these separate demonstrations with a single research request that needs multiple sources, asks before saving, then verifies and displays the saved result.

## Claims to hold back

General autonomous planning, persistent or semantic memory, long-running background tasks, parallel tools, arbitrary browser interaction, support for every website, reliable authenticated playback control, automatic video transcripts, complete mid-turn failover and safe operation on arbitrary workspaces. A fully green browser suite and live validation across all providers are also unsupported by current evidence.

## Five improvements before publishing

1. Make create exclusive, classify protected paths consistently and align actual delete approval with documentation.
2. Enforce task-specific tool scope and egress in the registry.
3. Log safe metadata only, cap local I/O and update affected dependencies.
4. Fix the browser test gate and verify the live model endpoint used in the demo.
5. Demonstrate verified end-to-end task completion and partial outcomes when a step fails.

## Interview discussion

- Why must native continuation stay pinned to the provider, model and upstream backend? How would you resume with existing evidence after provider loss while avoiding duplicate effects?
- What grants registry authority when a model proposes a tool? Which decisions should depend on exact user intent, arguments, workspace rights or resource identity?
- How do per-turn IDs and result compaction preserve prior tool outcomes? What evidence supports safe sequential execution and batch rejection?
- How do you know a task completed? Compare a requested media change, a provider success message and a verified filesystem postcondition.
- How do you isolate browser research scope and distinguish ranked sources from claims supported by evidence? Which scope invariants did the fixture browser exercise?
- What survives a process restart? Where would you persist a checkpoint, how would you remove it, and how would you handle a crash after a side effect?
- How would you measure success, wrong-tool selection, partial completion, latency, quota cost and safe recovery using an evaluation catalog?

**Likely senior critique.** Risk labels and tool schemas do not guarantee authorization, exact actions can succeed without achieving the goal, and a passing fixture suite cannot substitute for live browser/provider contract checks. The central orchestrator and duplicated registrations make changes hard to reason about. The best response is a small verified workflow with clear permission boundaries, observable failure handling and evidence that matches the resume claims.
