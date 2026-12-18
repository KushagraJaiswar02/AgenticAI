# Research orchestration design

[`run_research`](../../app/browser_research.py) retains the existing flat flow for ordinary research. A numbered list of explicit research areas enters `_execute_stages`. Each stage has a name, original scope, matching objectives, a source requirement, dependencies, private browser research state, allotted budgets, actual usage and result status. This change reuses `_collect_stage` for browser work in both flows.

1. Parse the explicit requirements and pass one strategy request to the model. Keys bind to the user-supplied stage names. Missing or invalid query suggestions use those stage scopes to build bounded search queries.
2. Execute dependency-ready stages. `_dependency_order` makes declared prerequisites available first even when listed later in the prompt. A missing prerequisite or unsatisfied prerequisite blocks only its dependents. A conceptual dependency can remain part of the final design while the evidence for each area is collected independently.
3. Allocate from the same request-wide ceilings. Each stage records searched queries, candidates, operation counts and browser outcomes. Pages, excerpts and accepted source identities stay with the stage. A previously counted canonical source cannot meet a second stage's distinct-source requirement.
4. Run at most one follow-up pass for unfinished stages with usable remaining allowance. The pass reuses accepted evidence and visited identities. Independent stages keep their earlier coverage.
5. Aggregate evidence and require all stage objectives and source floors plus task-wide source count and diversity. Incomplete tasks show partial excerpts and stage-specific gaps. Complete evidence can proceed to synthesis, structural validation, file creation and verification.

A stage is **complete** when its requirements pass, **partial** when it has excerpts with unmet requirements, **failed** when attempted collection yields no usable evidence, and **blocked** when a dependency or the budget prevents it from proceeding. A block during continuation can coexist with earlier failed attempts. A task can reach complete evidence while synthesis, creation or readback still fails. JARVIS confirms the requested report only after all checks succeed.

The MERN stage sequence derives from the prompt. Its requested failure analysis, trade-offs, source register and architecture proposal are synthesis requirements. This design adds a bounded staged flow to the existing research path. It does not introduce a general task graph, arbitrary tools or cross-turn workflow persistence.
