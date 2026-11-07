"""Run one real-provider prompt and show ordered audited tool executions."""
import sys
from unittest.mock import patch
from app import main as entry
from app.audit import AuditLogger


def run(prompt):
    calls = []
    original = AuditLogger.record

    def record(self, **item):
        if item.get("tool_name"):
            calls.append(item["tool_name"])
        return original(self, **item)

    messages = iter((prompt, "exit"))
    with patch.object(entry, "read_input", side_effect=lambda: next(messages)), patch.object(AuditLogger, "record", record):
        status = entry.main()
    print("Ordered audited tool events:")
    for name in calls:
        print(name)
    return status


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -m scripts.run_prompt "your prompt"')
    raise SystemExit(run(sys.argv[1]))
