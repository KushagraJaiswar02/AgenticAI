# Changed files

This list covers the research-to-synthesis change. The working tree already contained research capability and other remediation changes.

- [`app/browser_observation.py`](../../app/browser_observation.py) selects command-specific prose and carries bounded passage offsets through extraction.
- [`app/browser_research.py`](../../app/browser_research.py) checks requirement support, deduplicates Git manual versions, assembles the evidence packet, preserves evidence before synthesis and restores it for bounded continuation.
- [`app/research_support.py`](../../app/research_support.py) checks the explicit Git comparisons and applies a prose requirement to other staged topics.
- [`app/research_requirements.py`](../../app/research_requirements.py) parses the last requested heading correctly and recognizes an explicit request to save a partial report.
- [`app/research_synthesis.py`](../../app/research_synthesis.py) validates output and citations, checks support, records sanitized diagnostics, bounds correction, and renders grounded complete or partial reports.
- [`app/research_checkpoints.py`](../../app/research_checkpoints.py) stores and expires bounded evidence snapshots in SQLite.
- [`app/gemini_provider.py`](../../app/gemini_provider.py) exposes empty research summary output to the synthesis validator while keeping the ordinary adapter error.
- [`app/main.py`](../../app/main.py) configures checkpoint storage under the existing protected logs directory.
- [`app/orchestrator.py`](../../app/orchestrator.py) wires in checkpoint recovery and diagnostics and verifies the requested path and contents independently after creation.
- [`tests/data/git_research_assignment.txt`](../../tests/data/git_research_assignment.txt) preserves the original Git prompt.
- [`tests/test_research_synthesis.py`](../../tests/test_research_synthesis.py) covers the original prompt, rejection categories, evidence gaps, bounded correction, persistence, partial authorization and readback.
- [`tests/test_gemini.py`](../../tests/test_gemini.py) exercises a no-text Gemini SDK response in research mode.
- [`tests/test_research_assignments.py`](../../tests/test_research_assignments.py) checks the conservative report result when the previous fixture supplies topics but no verified failure scenarios, and checks direct evidence recovery after provider failure.
- [`tests/test_remediation_scenarios.py`](../../tests/test_remediation_scenarios.py) updates the Chromium save/readback fixture to supply a prose passage for its topic and a grounded JSON synthesis response.
