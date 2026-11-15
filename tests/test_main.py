from pathlib import Path

from app.fake_provider import FakeLLMProvider
from app.filesystem_context import FilesystemContext
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.llm import LLMResponse, ToolCall
from app.main import _run_cli_loop
from app.orchestrator import Orchestrator
from app.tools import ToolRegistry
import pytest


@pytest.mark.parametrize("proposed", ["test.txt", "100 in test.txt"])
@pytest.mark.parametrize("range_text", ["1 to 100", "from 1 to 100"])
def test_write_range_targets_exact_file_and_reports_result(tmp_path, proposed, range_text):
    target = tmp_path / "test.txt"
    target.write_text("old", encoding="utf-8")
    content = "print('caf\u00e9')\nprint(1)\n"
    prompts = []
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("write_file", {"path": proposed, "content": content})),
        LLMResponse(text="Successfully written into bogus.txt"),
    ])
    registry = ToolRegistry(create_filesystem_tools(FilesystemBoundary([tmp_path])))
    orchestrator = Orchestrator(provider, registry, confirmation_callback=lambda prompt: prompts.append(prompt) or "yes")

    reply = orchestrator.process(f"write a python code of printing numbers {range_text} in test.txt")

    assert "overwrite" in prompts[0] and str(target) in prompts[0]
    assert target.read_text(encoding="utf-8") == content
    assert not (tmp_path / "100 in test.txt").exists()
    assert reply == f"Wrote {target.stat().st_size} bytes to {target}."


@pytest.mark.parametrize("decline", ["no", ""])
def test_declined_delete_is_cancelled_at_info(tmp_path, caplog, decline):
    target = tmp_path / "test.txt"
    target.touch()
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall("delete_file", {"path": str(target)}))])
    registry = ToolRegistry(create_filesystem_tools(FilesystemBoundary([tmp_path])))
    orchestrator = Orchestrator(provider, registry, confirmation_callback=lambda _: decline)
    with caplog.at_level("INFO"):
        assert orchestrator.process("delete test.txt") == "Cancelled, nothing was changed."
    assert target.exists()
    assert any(record.levelname == "INFO" and "Cancelled" in record.message for record in caplog.records)


def test_cli_names_blocked_list_and_reason(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall("list_directory", {"path": str(tmp_path)}))])
    orchestrator = Orchestrator(provider, ToolRegistry(create_filesystem_tools(FilesystemBoundary([workspace]))))
    messages = iter([f"list {tmp_path}", "exit"])
    monkeypatch.setattr("app.main.read_input", lambda: next(messages))
    assert _run_cli_loop(orchestrator, orchestrator._logger) == 0
    assert "I blocked list_directory because the requested path is outside JARVIS's allowed filesystem area." in capsys.readouterr().out


def test_write_asks_for_filename_when_provider_invents_one(tmp_path):
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("write_file", {"path": "guessed.txt", "content": "data"})),
    ])
    registry = ToolRegistry(create_filesystem_tools(FilesystemBoundary([tmp_path])))
    orchestrator = Orchestrator(provider, registry, confirmation_callback=lambda _: pytest.fail("Unexpected confirmation"))
    assert orchestrator.process("write the Python code") == "Which filename should I write to?"
    assert not (tmp_path / "guessed.txt").exists()


def test_numbered_filename_and_save_into_new_filename_in_context(tmp_path):
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("create_file", {"name": "notes 100.txt", "content": "hello"})),
        LLMResponse(text="Done."),
        LLMResponse(tool_call=ToolCall("write_file", {"path": "guessed.md", "content": "hello"})),
        LLMResponse(text="Done."),
        LLMResponse(tool_call=ToolCall("write_file", {"path": "guessed.md", "content": "updated"})),
        LLMResponse(text="Done."),
    ])
    boundary = FilesystemBoundary([tmp_path])
    context = FilesystemContext.create(tmp_path, boundary)
    registry = ToolRegistry(create_filesystem_tools(boundary, context))
    orchestrator = Orchestrator(provider, registry, confirmation_callback=lambda _: "yes")
    notes = tmp_path / "notes 100.txt"
    report = tmp_path / "report.md"
    assert orchestrator.process("create a file called notes 100.txt") == f"Created {notes} (5 bytes written)."
    assert orchestrator.process("save that into report.md") == f"Wrote 5 bytes to {report}."
    assert notes.read_bytes() == report.read_bytes() == b"hello"
    assert orchestrator.process("write updated into it") == f"Wrote 7 bytes to {report}."
    assert report.read_bytes() == b"updated"
    assert not (tmp_path / "guessed.md").exists()


def test_write_into_it_asks_for_filename_without_recent_file(tmp_path):
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall("write_file", {"path": "guessed.txt", "content": "hello"})),
    ])
    registry = ToolRegistry(create_filesystem_tools(FilesystemBoundary([tmp_path])))
    orchestrator = Orchestrator(provider, registry, confirmation_callback=lambda _: pytest.fail("Unexpected confirmation"))
    assert orchestrator.process("write hello into it") == "Which filename should I write to?"
    assert not list(tmp_path.iterdir())


def test_policy_refusal_names_the_blocked_action(tmp_path):
    from app.filesystem_tools import DeleteFileTool
    from app.policy import RiskLevel

    class ForbiddenDelete(DeleteFileTool):
        risk_level = RiskLevel.FORBIDDEN

    target = tmp_path / "test.txt"
    target.touch()
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall("delete_file", {"path": str(target)}))])
    registry = ToolRegistry([ForbiddenDelete(FilesystemBoundary([tmp_path]))])
    reply = Orchestrator(provider, registry).process("delete test.txt")
    assert reply == "I blocked delete_file because this capability is forbidden by JARVIS policy."
    assert target.exists()


def test_cli_starts_with_workspace_outside_launch_directory(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from app import main as app_main
    from app.config import load_settings

    project = tmp_path / "JARVIS"
    workspace = tmp_path / "JARVIS_TESTING_workspace"
    project.mkdir()
    workspace.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setenv("JARVIS_WORKSPACE", str(workspace))
    monkeypatch.delenv("JARVIS_PROJECT_ROOT", raising=False)
    monkeypatch.delenv("JARVIS_ALLOWED_ROOTS", raising=False)
    settings = load_settings(dotenv_path=str(tmp_path / "missing.env"))
    monkeypatch.setattr(app_main, "load_settings", lambda: settings)
    for name in ("configure_logging", "_log_ollama_status", "Database", "create_llm_provider"):
        monkeypatch.setattr(app_main, name, Mock())
    monkeypatch.setattr(app_main, "_run_cli_loop", Mock(return_value=0))

    assert app_main.main() == 0
    assert FilesystemBoundary(list(settings.filesystem_allowed_roots)).roots == (workspace,)


def test_startup_warns_with_resolved_workspace_and_roots(tmp_path, monkeypatch, caplog):
    import logging
    from app import main as app_main
    from app.config import ConfigurationError, Settings

    workspace = tmp_path / "workspace"
    root = tmp_path
    workspace.mkdir()
    logger = logging.getLogger("test.startup")
    monkeypatch.setattr(app_main, "configure_logging", lambda: logger)
    monkeypatch.setattr(app_main, "load_settings", lambda: Settings(jarvis_workspace=str(workspace), filesystem_allowed_roots=(str(root),)))
    def stop_startup(*args):
        raise ConfigurationError("stop")
    monkeypatch.setattr(app_main, "_log_ollama_status", stop_startup)
    with caplog.at_level(logging.WARNING, logger=logger.name):
        assert app_main.main() == 1
    assert str(workspace) in caplog.text
    assert str(root) in caplog.text


def test_cli_skips_blank_input_after_successful_create_file(tmp_path: Path, monkeypatch, capsys):
    workspace = tmp_path / "JARVIS"
    workspace.mkdir()
    boundary = FilesystemBoundary([workspace])
    context = FilesystemContext.create(workspace, boundary)
    provider = FakeLLMProvider([
        LLMResponse(tool_call=ToolCall(
            "create_file",
            {"name": "square.py", "location": "workspace", "content": "print('square')"},
        )),
        LLMResponse(text="Created square.py with the requested Python code."),
    ])
    orchestrator = Orchestrator(provider, ToolRegistry(create_filesystem_tools(boundary, context)))
    inputs = iter([
        "create a file called square.py and write python code for square pattern printing in it",
        "",
        "exit",
    ])
    monkeypatch.setattr("app.main.read_input", lambda: next(inputs))

    assert _run_cli_loop(orchestrator, orchestrator._logger) == 0

    output = capsys.readouterr().out
    assert f"Created {workspace / 'square.py'} (15 bytes written)." in output
    assert "could not process that request" not in output
    assert (workspace / "square.py").read_text(encoding="utf-8") == "print('square')"
    assert len(provider.calls) == 2
