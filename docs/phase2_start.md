# Phase 2 starting point

Phase 1's exit gate is **pending Kush's correctness marks** on the ten YouTube matrix tasks.

## First: research source selection

For the three-AI-companies prompt, the acceptance test is that the answer cites each company's own domain. Baseline: tasks 1 and 3 of batch `research-20261109-014514` opened third-party sources rather than the requested company or provider websites.

## Second: vague requests

Ask a clarifying question instead of guessing. Research task 11 guessed that “the best one” meant laptops; YouTube matrix task 8 asked which channel the user meant.

## Chaining and measurement

The per-task LLM transport-attempt cap defaults to 20. Keep metrics logging on, and rerun the quota audit after chaining exists.

## Open and unexplained

- The approximately 210-request Gemini day around November 6 remains unexplained.
- The cause of the repeated Chromium interception is unverified.
- The approximately 2.7k fixed prompt overhead per call has not been split into verified system-prompt and tool-schema components.
- Outcome accuracy for tasks with weak answers remains unresolved.

## Deferred on purpose

Caching, prompt trimming, local models, and personality.
