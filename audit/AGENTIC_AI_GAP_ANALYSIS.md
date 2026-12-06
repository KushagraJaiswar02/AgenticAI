# Agentic AI gap analysis

## Overall maturity

**Bounded agent prototype.** JARVIS executes real tools and can use their results for multiple actions. Browser research goes further by deriving objectives, collecting evidence and selecting subsequent pages within explicit limits. General execution follows provider proposals and domain-specific branches. There is no durable plan with verified milestones, resumable execution or general authorization scoped to the user's objective.

## Fifteen maturity criteria

1. **Natural-language task understanding — PARTIALLY IMPLEMENTED.** Explicit domain matchers, local patterns and a model-driven path coexist. Narrow ambiguity and continuation cases pass. Live open-ended model quality is unknown. `app/local_router.py:38–205`, `app/orchestrator.py:189`, T01/T12.
2. **Planning and task decomposition — PARTIALLY IMPLEMENTED.** Research produces objectives and a queue. No general plan representation. `app/browser_research.py:109–184`, T02.
3. **Dynamic tool selection — IMPLEMENTED — VERIFIED in fixtures.** Runtime publishes schemas and acts on normalized model-selected calls. Real model usefulness is outside this run. `app/orchestrator.py:1063,1260`, T03/T19.
4. **Multi-step tool execution — IMPLEMENTED — VERIFIED in scoped flows.** Search-to-read and multi-page Chromium evidence passed. Several other browser regressions fail. `app/orchestrator.py:1260–1753`, T03/T07.
5. **State tracking — PARTIALLY IMPLEMENTED.** Per-turn call replay sets, request scopes, conversation state and domain bindings. No durable task state or record of general plan milestones. `app/session.py:92`, `app/llm.py`, T16/T17.
6. **Memory and context retrieval — PARTIALLY IMPLEMENTED.** Recency, domain references and typed entities. No persistent, semantic or cross-session retrieval. `app/session.py:160–210`, `app/entity_context.py:81`, T16/T17.
7. **Tool-result interpretation — IMPLEMENTED — VERIFIED in fixtures.** Native history pairing, compaction, deterministic output and bounded summaries. Claim-level accuracy across providers remains unmeasured. `app/tool_result_compaction.py`, T03/T19.
8. **Execution verification — PARTIALLY IMPLEMENTED.** Browser observation, file existence/size, YouTube readback and SMTC checks differ in assurance. No general completion criterion. `app/filesystem_tools.py:307`, `app/youtube/rating_tools.py:88–100`, T05.
9. **Failure recovery — PARTIALLY IMPLEMENTED.** Initial provider failover, partial evidence or local output, narrow recovery on known failures. Most native continuations remain pinned. `app/provider_manager.py:57–220`, T09/T10/T18.
10. **Retry and replanning — PARTIALLY IMPLEMENTED.** Schema retry, bounded research candidate reconsideration and provider cooldown. No general goal-aware replanning. `app/orchestrator.py:1430–1452`, `app/browser_research.py:161–338`, T08/T15.
11. **Human-in-the-loop approvals — IMPLEMENTED — UNRELIABLE as a safety boundary.** Exact approval tokens and ambiguity handling are verified in fixtures. Concrete create behavior bypasses the documented write boundary and delete uses ordinary approval. `app/confirmation.py:26–63`, `app/filesystem_tools.py:291–311,386–404`, T13.
12. **Safe autonomous execution — IMPLEMENTED — UNRELIABLE as a general guarantee.** Bounded read-only research with scope restrictions and tested controls. Tool authority and mutation gaps prevent trust with important data. [Security findings](SECURITY_AUDIT.md).
13. **Long-running task management — NOT IMPLEMENTED.** Synchronous terminal and per-request budgets exist. Queue, progress, persisted checkpoints, pause/resume and cancellation API are absent. `app/main.py:114–137`, T14/T15.
14. **Multi-provider orchestration — PARTIALLY IMPLEMENTED.** Four adapters, fixture-verified fallbacks, pinned continuations and a browser-only exception. No live interoperability validation in this audit. `app/provider_manager.py:57–220`, T18.
15. **Observability and traceability — PARTIALLY IMPLEMENTED.** Correlated timing, quota, tool audits and token estimates are fixture-tested. Logs can carry sensitive content. No durable task audit with restricted access/retention or release quality telemetry. `app/metrics.py:65–76,177–332`, `app/audit.py:18–41`.

## Evidence to show for an Agentic AI Engineer role

- **LLM and API integration.** Show four adapters translating a shared protocol, provider-specific failure classification and native call pinning. Add a shared adapter contract suite with opt-in live text and one-tool checks for the actual demo provider. Existing `tests/test_agent_reliability.py` is a starting point.
- **Prompt design and function calling.** Show schema validation feedback, typed tool summaries and evidence prompts. Add evaluations for wrong-tool selection, prompt ambiguity, context pressure and unsupported evidence. Define measurable tool/argument accuracy and test synthetic inputs. See T08/T12/T19.
- **Agent orchestration and planning.** Show real multi-step action, scoped research objectives and partial completion. Add one portfolio workflow with a typed goal, explicit allowed tools, completion predicates and a bounded recovery path. T03/T07 demonstrate building blocks.
- **Memory management.** Show short-term references, TTL and isolation. Introduce resumable task state only when it enables a demo workflow. Require per-session persistence boundaries and deletion tests before claiming durable memory. T16/T17.
- **Browser automation.** Demonstrate actual navigation and evidence extraction with a reliable fixture scenario. Fix integration assertions and test public search as an opt-in. Generic web interaction is outside the current application toolset. T06/T07.
- **Error recovery.** Show the real local fallback on provider outage, then add deterministic reporting of verified, failed and uncertain steps. Test provider death after a side effect and ensure no repeated mutation. T09/T18.
- **Human-in-the-loop design and security.** Show an exact target confirmation and declined fixture operation. Add central scope and enforce it through registry entry points, constrain outputs and close write-boundary defects. T13 and S1–S9.
- **Testing/evaluation.** Show the deterministic suite with its environment, current Chromium failure count and a reproducible, credential-free demo script. Add CI gates split by runtime boundary and a small task evaluation scorecard. Coverage and pass count answer different questions. [Test evidence](TEST_RESULTS.md)
- **Real-world automation.** In a disposable workspace, define a research-to-file workflow with endpoint conditions, source inspection, explicit save and independent readback. That single workflow demonstrates integration, evidence and side-effect verification once P1 is complete.
