import os
import time
from pathlib import Path

import pytest

from app.fake_provider import FakeLLMProvider
from app.filesystem_context import FilesystemContext
from app.filesystem_security import FilesystemBoundary, FilesystemBoundaryError
from app.filesystem_tools import ReadFileTool, WriteFileTool, SearchFilesTool
from app.llm import LLMResponse, ToolCall
from app.orchestrator import Orchestrator
from app.session import ConversationState
from app.tools import ToolRegistry, ToolExecutionError
from app.policy import PolicyAction, PolicyDecision, PolicyDeniedError, PolicyEngine, RiskLevel


@pytest.fixture
def environment(tmp_path):
    project = tmp_path / 'project'
    project.mkdir()
    boundary = FilesystemBoundary([tmp_path])
    context = FilesystemContext.create(tmp_path, boundary, project)
    tool = ReadFileTool(boundary, context)
    return tmp_path, project, context, tool, ToolRegistry([tool])


def test_exact_and_project_relative_paths(environment):
    _, project, _, _, registry = environment
    file = project / 'requirements.txt'
    file.write_text('exact')
    assert registry.execute('read_file', {'path': str(file)}).data['content'] == 'exact'
    assert registry.execute('read_file', {'path': 'requirements.txt'}).data['path'] == str(file)


def test_unique_nested_case_insensitive_match(environment):
    _, project, _, _, registry = environment
    folder = project / 'nested'
    folder.mkdir()
    (folder / 'Alpha.TXT').write_text('found')
    result = registry.execute('read_file', {'path': 'missing/alpha.txt'})
    assert result.data['path'] == str(folder / 'Alpha.TXT')
    assert result.data['content'] == 'found'


def test_wrong_extension_suggests_without_reading(environment):
    _, project, context, _, registry = environment
    (project / 'requirements.txt').write_text('secret')
    result = registry.execute('read_file', {'path': 'requirements.md'})
    assert result.data['status'] == 'not_found'
    assert result.data['suggestions'] == [str(project / 'requirements.txt')]
    assert 'content' not in result.data and context.last_read_file is None


def test_ambiguous_rank_and_ignored_directories(environment):
    workspace, project, context, _, registry = environment
    files = [project / 'a' / 'file.txt', project / 'deep' / 'b' / 'file.txt', workspace / 'other' / 'file.txt']
    for i, file in enumerate(files):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(str(i))
        os.utime(file, (time.time() + i, time.time() + i))
    ignored = project / 'node_modules' / 'file.txt'
    ignored.parent.mkdir()
    ignored.write_text('ignored')
    data = registry.execute('read_file', {'path': 'file.txt'}).data
    assert data['status'] == 'ambiguous' and data['total_count'] == 3
    assert [item['path'] for item in data['candidates']] == list(map(str, files))
    assert all('size' in item and 'last_modified' in item for item in data['candidates'])
    assert context.last_read_file is None


@pytest.mark.parametrize('selection', ['2', 'the second one', 'beta'])
def test_ambiguous_followup_reads_selected_path(environment, selection):
    _, project, context, _, registry = environment
    for name in ('alpha', 'beta'):
        folder = project / name
        folder.mkdir()
        (folder / 'same.txt').write_text(name)
    # Set stable ranking independent of filesystem timestamp resolution.
    os.utime(project / 'alpha' / 'same.txt', (100, 100))
    os.utime(project / 'beta' / 'same.txt', (200, 200))
    provider = FakeLLMProvider([LLMResponse(tool_call=ToolCall('read_file', {'path': 'same.txt'}, 'call-1'))])
    state = ConversationState(filesystem_context=context)
    agent = Orchestrator(provider, registry, state=state)
    first = agent.process('read same.txt')
    assert 'Which file' in first and '1.' in first and '2.' in first
    event = next(m for m in state.recent_messages() if m.content.startswith('TOOL_RESULT read_file'))
    assert 'ambiguous' in event.content and 'same.txt' in event.content
    answer = agent.process(selection)
    expected = 'alpha' if selection in ('2', 'the second one') else 'beta'
    assert str(project / expected / 'same.txt') in answer
    assert context.last_read_file == project / expected / 'same.txt'
    assert 'ambiguous' not in next(m for m in state.recent_messages() if m.content.startswith('TOOL_RESULT read_file')).content


def test_write_does_not_resolve_to_existing_file(environment):
    workspace, project, context, _, _ = environment
    target = project / 'nested' / 'same.txt'
    target.parent.mkdir()
    target.write_text('original')
    tool = WriteFileTool(FilesystemBoundary([workspace]), context)
    assert tool.normalize_arguments({'path': 'same.txt', 'content': 'new'})['path'] == str(workspace / 'same.txt')
    assert target.read_text() == 'original'


def test_boundary_rejects_external_path(environment, tmp_path):
    _, _, _, _, registry = environment
    with pytest.raises(FilesystemBoundaryError):
        registry.execute('read_file', {'path': str(tmp_path.parent / 'outside.txt')})


def test_resolved_path_is_rechecked_by_policy(environment):
    workspace, project, context, tool, _ = environment
    target = project / 'nested' / 'restricted.txt'
    target.parent.mkdir()
    target.write_text('private')
    class PathPolicy(PolicyEngine):
        def evaluate(self, tool, arguments=None):
            if arguments['path'] == str(target):
                return PolicyDecision(PolicyAction.DENY, RiskLevel.SAFE, 'denied target')
            return super().evaluate(tool, arguments)
    registry = ToolRegistry([tool], policy_engine=PathPolicy())
    with pytest.raises(PolicyDeniedError, match='denied target'):
        registry.execute('read_file', {'path': 'restricted.txt'})
    assert context.last_read_file is None


def test_ambiguity_shows_eight_and_reports_remainder(environment):
    _, project, _, _, registry = environment
    for index in range(10):
        directory = project / str(index)
        directory.mkdir()
        (directory / 'same.txt').write_text('content')
    result = registry.execute('read_file', {'path': 'same.txt'}).data
    assert len(result['candidates']) == 8 and result['more'] == '[2 more not shown]'


def test_search_files_uses_same_pruning(environment):
    workspace, project, context, _, _ = environment
    for folder in ('normal', 'node_modules', '.venv'):
        directory = project / folder
        directory.mkdir()
        (directory / 'file.txt').write_text('content')
    registry = ToolRegistry([SearchFilesTool(FilesystemBoundary([workspace]), context)])
    data = registry.execute('search_files', {'root': str(project), 'pattern': 'file.txt'}).data
    assert [item['path'] for item in data['matches']] == [str(project / 'normal' / 'file.txt')]


def test_incomplete_search_never_reads_single_unverified_match(environment, monkeypatch):
    import app.filesystem_tools as module
    _, project, context, _, registry = environment
    folder = project / 'nested'
    folder.mkdir()
    (folder / 'file.txt').write_text('content')
    monkeypatch.setattr(module, 'SEARCH_TIMEOUT_SECONDS', 0)
    with pytest.raises(ToolExecutionError, match='10-second limit'):
        registry.execute('read_file', {'path': 'file.txt'})
    assert context.last_read_file is None
