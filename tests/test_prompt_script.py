from unittest.mock import patch
from app.audit import AuditLogger
from scripts import run_prompt


def test_multiturn_replay_groups_audit_events(capsys):
    def fake_main():
        for name in ('one', 'two'):
            assert run_prompt.entry.read_input() == name
            AuditLogger().record(tool_name='tool_' + name)
        assert run_prompt.entry.read_input() == 'exit'
        return 0
    with patch.object(run_prompt.entry, 'main', side_effect=fake_main):
        assert run_prompt.run_script(['one', 'two']) == 0
    output = capsys.readouterr().out
    assert 'Turn 1: one\nTool events: tool_one' in output
    assert 'Turn 2: two\nTool events: tool_two' in output
