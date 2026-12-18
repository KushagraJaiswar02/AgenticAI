# Answer depth design

[TaskAssessment](../../app/answer_depth.py) separates the form of the answer from the effort required to establish it. `DIRECT` calls for the necessary fact or result. `EXPLANATORY` adds useful context. `DETAILED` covers the requested reasoning and trade-offs. `COMPREHENSIVE` addresses distinct requirement dimensions and limitations. These choices do not set a word count. An explicit brief or one-sentence request takes precedence for the response. A detailed artifact can be delivered with a short final status message.

Categories include factual, conceptual, technical explanation, comparison, implementation, troubleshooting, local audit, research, multi-stage work and artifact creation. Explicit scope, deliverables, current-information cues, source and tool expectations, and domain stakes contribute to the decision. Local project audits retain local inspection, and the planner treats the required observations as prerequisites for conclusions.

The system records an internal completion outcome independently from the success of a provider call. A response that claims a file was saved cannot establish that it exists. A complete structured research report needs sufficient evidence and addressed deliverables, and an explicitly requested file needs matched readback. A partial result can retain directly supported findings. The normal factual route uses no extra judge or visible planning transcript.

Examples exercised in tests:

- “What is a JWT?” takes the explanatory text route.
- “Explain MongoDB compound indexes and their trade-offs” takes the detailed text route and does not automatically search.
- A production indexing or checkout design can require structured research even when the user asks for a brief final answer.
- “Only give me the final answer” suppresses process narration in the generation instructions. It does not remove tool or evidence obligations.
