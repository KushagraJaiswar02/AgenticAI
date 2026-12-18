# Requirement parsing audit

[`parse_research_requirements`](../../app/research_requirements.py) runs before the model. It retains the original prompt and extracts the numeric source count, exact-count flag, stage scope, explicit dependencies, source diversity cue, Markdown output location, section order and failure scenario counts. The model can suggest searches. It cannot lower the deterministic requirements.

## Authentication

The original phrase “at least 3 distinct, relevant official documentation pages” reproduced a one-source default. The source expression recognized limited qualifiers and missed the comma-separated sequence. It now accepts that exact phrase, “at least 3 sources,” “minimum of five distinct pages,” “three or more official sources” and “exactly four sources.” The authentication fixture now yields three and the basename `auth-security-test.md` at the configured workspace root.

The original report regex required a terminator after the filename or within its limited save grammar. Explicit workspace language followed by a comma and readback did not match. The replacement recognizes quoted and plain Markdown basenames, current directory and current workspace destinations, and common independent-read or verify clauses. Multiple target names, path traversal and arbitrary destination paths fail closed. A current directory clause uses the assistant's working directory. A workspace clause uses the configured workspace root.

## MERN

The prompt yields five named collection stages, one required relevant page per stage by default, at least two source domains, and `jarvis_research_assessment.md` at the workspace root. The overall count defaults to one independently of each stage floor. The stage minima and unique-source check require at least five accepted pages across this assignment. The parser captures twelve requested section headings, at least five failure scenarios and at least three race-condition or payment-integrity scenarios. Explicit syntax such as `(2) Checkout [after: Inventory]: …` adds a hard dependency. Conceptual dependencies in the original MERN prompt remain synthesis requirements.

[`_deliverable_issue`](../../app/browser_research.py) checks section names and their order in the response and counts distinct scenario subheadings. [`_save_research_report`](../../app/orchestrator.py) compares the whole independently read file with the intended text. That verifies structure and saved contents. The depth of each analysis and support for individual claims still depend on the extracted evidence and model synthesis.

Reproduce with `python -m pytest tests/test_research_assignments.py -q`. The fixture preserves both original inputs verbatim. The parameterized tests cover location, punctuation, report ambiguity, numbered sections, local and global source floors and exact counts.
