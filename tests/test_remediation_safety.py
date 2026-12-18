from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app import filesystem_security, filesystem_tools, metrics
from app.confirmation import ConfirmationManager
from app.filesystem_security import FilesystemBoundary, FilesystemBoundaryError, ProtectedFileError
from app.filesystem_tools import create_filesystem_tools
from app.policy import ConfirmationDeclinedError, ConfirmationRequiredError, PolicyDeniedError
from app.tools import ToolArgumentError, ToolRegistry


def registry_at(path, **kwargs):
    boundary = FilesystemBoundary([path], protected_paths=(path / "private-storage",))
    return ToolRegistry(create_filesystem_tools(boundary), **kwargs)


def test_create_exclusively_verifies_bytes_and_handles_io_failure(tmp_path, monkeypatch):
    registry = registry_at(tmp_path)
    file = tmp_path / "example.txt"
    result = registry.execute("create_file", {"path": str(file), "content": "first\n"})
    assert result.success and result.data["verified"] and result.data["bytes_written"] == 6
    assert file.read_bytes() == b"first\n"
    collision = registry.execute("create_file", {"path": str(file), "content": "second"})
    assert not collision.success and "already exists" in collision.error and "approval" in collision.error
    assert file.read_bytes() == b"first\n"
    assert registry.execute("create_file", {"path": "empty.txt"}).data["bytes_written"] == 0
    assert (tmp_path / "empty.txt").read_bytes() == b""
    failed = tmp_path / "unavailable.txt"
    original_open = Path.open

    def denied(target, mode, *args, **kwargs):
        if target == failed and mode == "xb":
            raise PermissionError("synthetic write denial")
        return original_open(target, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    assert not registry.execute("create_file", {"path": str(failed)}).success
    assert not failed.exists()


def test_only_one_simultaneous_create_succeeds(tmp_path):
    target = tmp_path / "race.txt"

    def create(content):
        return registry_at(tmp_path).execute("create_file", {"path": str(target), "content": content})

    with ThreadPoolExecutor(max_workers=2) as pool:
        values = ("first", "second")
        results = list(pool.map(create, values))
    assert sum(result.success for result in results) == 1
    assert target.read_text(encoding="utf-8") == next(value for value, result in zip(values, results) if result.success)


@pytest.mark.parametrize(("name", "arguments"), [
    ("read_file", {"path": "private-storage/plain.txt"}),
    ("create_file", {"path": "private-storage/new.txt"}),
    ("write_file", {"path": "private-storage/plain.txt", "content": "new"}),
    ("delete_file", {"path": "private-storage/plain.txt"}),
    ("create_directory", {"path": "private-storage/child"}),
    ("change_directory", {"path": "private-storage"}),
    ("list_directory", {"path": "private-storage"}),
    ("search_files", {"root": "private-storage", "pattern": "*"}),
    *[(name, args) for name in ("copy_file", "move_file", "rename_file") for args in (
        {"source": "private-storage/plain.txt", "destination": "new.txt"},
        {"source": "normal.txt", "destination": "private-storage/new.txt"},
    )],
])
def test_protected_paths_are_checked_for_every_filesystem_tool(tmp_path, name, arguments):
    (tmp_path / "private-storage").mkdir()
    protected = tmp_path / "private-storage/plain.txt"
    protected.write_text("original", encoding="utf-8")
    (tmp_path / "normal.txt").write_text("permitted", encoding="utf-8")
    registry = registry_at(tmp_path)
    with pytest.raises(ProtectedFileError):
        registry.execute(name, arguments)
    assert protected.read_text(encoding="utf-8") == "original"
    assert registry.execute("read_file", {"path": "normal.txt"}).data["content"] == "permitted"


def test_traversal_and_resolved_link_targets(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "private-storage").mkdir()
    protected = workspace / "private-storage/plain.txt"
    protected.write_text("synthetic", encoding="utf-8")
    registry = registry_at(workspace)
    with pytest.raises(FilesystemBoundaryError):
        registry.execute("create_file", {"path": "../outside.txt"})
    assert not (tmp_path / "outside.txt").exists()
    alias = workspace / "alias.txt"
    try:
        alias.symlink_to(protected)
    except OSError:
        pytest.skip("Creating symlinks is unavailable")
    with pytest.raises(ProtectedFileError):
        registry.execute("read_file", {"path": "alias.txt"})


def test_registered_delete_binds_strong_single_use_approval(tmp_path):
    clock = [0.0]
    registry = registry_at(tmp_path, confirmation_manager=ConfirmationManager(ttl_seconds=2, clock=lambda: clock[0]))
    for name in ("one.txt", "two.txt"):
        (tmp_path / name).touch()

    def request():
        with pytest.raises(ConfirmationRequiredError, match="CONFIRM DELETE") as pending:
            registry.execute("delete_file", {"path": "one.txt"})
        return pending.value.request

    def delete(token, reply="CONFIRM DELETE", path="one.txt"):
        return registry.execute("delete_file", {"path": path}, confirmation_request=token, confirmation_response=reply)

    with pytest.raises(ConfirmationRequiredError):
        delete(None)
    with pytest.raises(PolicyDeniedError):
        delete(request(), "yes")
    with pytest.raises(ConfirmationDeclinedError):
        delete(request(), "no")
    with pytest.raises(PolicyDeniedError):
        delete(request(), path="two.txt")
    expired = request()
    clock[0] += 3
    with pytest.raises(PolicyDeniedError):
        delete(expired)
    assert (tmp_path / "one.txt").exists() and (tmp_path / "two.txt").exists()
    approved = request()
    assert delete(approved).success
    assert not (tmp_path / "one.txt").exists() and (tmp_path / "two.txt").exists()
    (tmp_path / "one.txt").touch()
    with pytest.raises(PolicyDeniedError):
        delete(approved)
    assert (tmp_path / "one.txt").exists()


def test_search_listing_read_and_retention_limits(tmp_path, monkeypatch):
    registry = registry_at(tmp_path)
    for i in range(6):
        (tmp_path / f"entry-{i}.txt").touch()
    (tmp_path / "large.txt").write_bytes(b"x" * 40)
    monkeypatch.setattr(filesystem_tools, "MAX_FILE_BYTES", 20)
    monkeypatch.setattr(filesystem_tools, "MAX_LIST_ENTRIES", 4)
    monkeypatch.setattr(filesystem_security, "MAX_SEARCH_ENTRIES", 4)
    assert registry.execute("list_directory", {}).data["truncated"]
    search = registry.execute("search_files", {"pattern": "entry-*.txt"}).data
    assert search["truncated"] and search["matches"]
    with pytest.raises(ToolArgumentError, match="up to 1 MB"):
        registry.execute("read_file", {"path": "large.txt"})
    for i in range(1100):
        registry.audit_logger.record(tool_name="read_file", request_id=str(i))
    assert len(registry.audit_logger.records) == 1000
    path = tmp_path / "rotation.jsonl"
    monkeypatch.setenv("JARVIS_METRICS_PATH", str(path))
    monkeypatch.setattr(metrics, "MAX_LOG_BYTES", 64)
    for _ in range(20):
        metrics.write({"type": "tool_call"})
    assert len(list(tmp_path.glob("rotation.jsonl*"))) == 2
