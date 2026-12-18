"""Bounded filesystem tools. No tool accepts arbitrary commands or recursion."""

from __future__ import annotations

import shutil
import fnmatch
import os
from datetime import datetime, timezone
from os.path import normcase
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.filesystem_security import FilesystemBoundary, FilesystemBoundaryError, ProtectedFileError, TraversalLimit
from app.filesystem_context import FilesystemContext
from app.path_resolver import PathResolver
from app.tools import Tool, ToolArgumentError, ToolExecutionError, ToolExecutionResult
from app.policy import RiskLevel

SEARCH_TIMEOUT_SECONDS = 10.0
MAX_FILE_BYTES = 1_000_000
MAX_LIST_ENTRIES = 1000


class WorkspaceTraversalLimit(ToolExecutionError):
    """A bounded search stopped before it inspected all entries."""


def _walk_files(root: Path, boundary: FilesystemBoundary):
    """Yield authorized regular files and fail closed if traversal is incomplete."""
    try:
        for path, is_directory in boundary.walk(root, seconds=SEARCH_TIMEOUT_SECONDS):
            if not is_directory:
                yield path
    except TraversalLimit as exc:
        raise WorkspaceTraversalLimit(str(exc)) from exc
    except OSError as exc:
        raise ToolExecutionError("Workspace search could not complete because of a filesystem error") from exc


class PathInput(BaseModel):
    path: str = Field(description="Absolute or current-directory-relative path.")


class ListDirectoryInput(PathInput):
    path: str = Field(default="current directory", description="Directory to list.")


class CreateFileInput(BaseModel):
    name: str | None = Field(default=None, description="File name without its parent path.")
    location: str | None = Field(default=None, description="Parent directory or workspace reference.")
    content: str | None = Field(default=None)
    path: str | None = Field(default=None, description="Full target path as an alternative to name and location.")

    @model_validator(mode="after")
    def require_target(self) -> "CreateFileInput":
        if not self.name and not self.path:
            raise ValueError("create_file requires name/location or path")
        return self


class CreateDirectoryInput(BaseModel):
    name: str | None = Field(default=None, description="Directory name without its parent path.")
    location: str | None = Field(default=None, description="Parent directory or workspace reference.")
    path: str | None = Field(default=None, description="Full target path as an alternative to name and location.")

    @model_validator(mode="after")
    def require_target(self) -> "CreateDirectoryInput":
        if not self.name and not self.path:
            raise ValueError("create_directory requires name/location or path")
        return self


class SearchInput(BaseModel):
    root: str | None = Field(default=None, description="Directory in which to start searching.")
    pattern: str


class ChangeDirectoryInput(BaseModel):
    location: str | None = Field(default=None, description="Named directory or workspace reference.")
    path: str | None = Field(default=None, description="Directory path as an alternative to location.")

    @model_validator(mode="after")
    def require_target(self) -> "ChangeDirectoryInput":
        if not self.location and not self.path:
            raise ValueError("change_directory requires location or path")
        return self


class FilePairInput(BaseModel):
    source: str
    destination: str


class WriteInput(PathInput):
    content: str


class FilesystemTool(Tool):
    boundary: FilesystemBoundary

    def __init__(self, boundary: FilesystemBoundary, context: FilesystemContext | None = None) -> None:
        self.boundary = boundary
        self.context = context or FilesystemContext.create(boundary.roots[0], boundary)
        self.resolver = PathResolver(self.context)

    def _path(self, value: str, *, exists: bool = False) -> Path:
        target = self.resolver.resolve(value)
        if self.name in {"create_file", "create_directory", "write_file", "delete_file", "copy_file", "move_file", "rename_file"}:
            if target.is_symlink() or target.is_junction():
                raise ProtectedFileError("Filesystem mutations cannot target a link.")
        return self.boundary.resolve_tool_path(target, must_exist=exists)

    def replay_arguments(self, arguments: BaseModel) -> dict[str, Any]:
        action = super().replay_arguments(arguments)
        if self.name in {"create_file", "create_directory"}:
            action.pop("name", None)
            action.pop("location", None)
        for key in ("path", "source", "destination"):
            if action.get(key):
                action[key] = normcase(action[key])
        return action

    def normalize_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(arguments)
        if normalized.get("name"):
            location = normalized.get("location") or normalized.get("directory") or "current directory"
            location_path = self.resolver.resolve(location)
            semantic_path = location_path / str(normalized["name"]).strip()
            if normalized.get("path"):
                existing_path = self.resolver.resolve(normalized["path"])
                if existing_path != semantic_path:
                    raise ToolArgumentError("Conflicting semantic and path arguments")
            normalized["path"] = str(semantic_path)
        if self.name == "write_file" and normalized.get("path") == normalized.get("content") and self.context.last_created_file:
            normalized["path"] = str(self.context.last_created_file)
        if self.name == "write_file" and normalized.get("path") == normalized.get("content") and not self.context.last_created_file:
            raise ToolArgumentError("Please specify which file to write; there is no recent file in context")
        for key in ("path", "root", "source", "destination"):
            if key in normalized:
                normalized[key] = str(self._path(normalized[key]))
        return normalized


class ChangeDirectoryTool(FilesystemTool):
    name = "change_directory"
    description = 'Change the working directory for subsequent filesystem requests.'
    input_model = ChangeDirectoryInput
    risk_level = RiskLevel.LOW

    def normalize_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(arguments)
        value = normalized.get("location") or normalized.get("path")
        if not value:
            raise ToolArgumentError("change_directory requires a location")
        normalized["path"] = str(self.resolver.resolve_directory_reference(value))
        return normalized

    def execute(self, arguments: ChangeDirectoryInput | dict[str, Any]) -> ToolExecutionResult:
        value = arguments.path if isinstance(arguments, ChangeDirectoryInput) else arguments["path"]
        path = self._path(value, exists=True)
        if not path.is_dir():
            raise ToolArgumentError("change_directory requires an existing directory")
        self.context.set_current_directory(path)
        return ToolExecutionResult(True, {"path": str(path), "cwd": str(path), "workspace_root": str(self.context.workspace_root), "status": "changed"})


class ListDirectoryTool(FilesystemTool):
    name = "list_directory"
    description = 'List entries in a directory, defaulting to the current directory.'
    input_model = ListDirectoryInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: PathInput | dict[str, Any]) -> ToolExecutionResult:
        path = self._path(arguments.path if isinstance(arguments, PathInput) else arguments.get("path", "current directory"), exists=True)
        if not path.is_dir():
            raise ToolArgumentError("Path is not a directory")
        self.context.remember_directory(path)
        entries = []
        truncated = False
        with os.scandir(path) as listing:
            for index, entry in enumerate(listing):
                if index >= MAX_LIST_ENTRIES:
                    truncated = True
                    break
                try:
                    self.boundary.resolve_tool_path(Path(entry.path))
                except (FilesystemBoundaryError, ProtectedFileError, OSError):
                    continue
                entries.append(entry.name)
        data = {"path": str(path), "entries": sorted(entries)}
        if truncated:
            data.update(status="partial", truncated=True)
        return ToolExecutionResult(True, data)


class SearchFilesTool(FilesystemTool):
    name = "search_files"
    description = 'Find files by name pattern under a directory.'
    input_model = SearchInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: SearchInput | dict[str, Any]) -> ToolExecutionResult:
        raw_root = arguments.root if isinstance(arguments, SearchInput) else arguments.get("root")
        if not raw_root:
            raw_root = str(self.context.search_root())
        root = self._path(raw_root, exists=True)
        pattern = arguments.pattern if isinstance(arguments, SearchInput) else arguments["pattern"]
        if not root.is_dir() or not pattern or len(pattern) > 200:
            raise ToolArgumentError("Search requires a directory and a bounded pattern")
        matches = []
        truncated = False
        try:
            for item in _walk_files(root, self.boundary):
                if fnmatch.fnmatch(item.name, pattern):
                    if len(matches) >= MAX_LIST_ENTRIES:
                        truncated = True
                        break
                    matches.append({"name": item.name, "path": str(item), "is_file": True})
        except WorkspaceTraversalLimit:
            truncated = True
        self.context.remember_directory(root)
        data = {"root": str(root), "matches": matches}
        if truncated:
            data.update(status="partial", truncated=True)
        return ToolExecutionResult(True, data)


class ReadFileTool(FilesystemTool):
    name = "read_file"
    description = 'Read text from a file.'
    input_model = PathInput
    risk_level = RiskLevel.SAFE

    def normalize_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(arguments)
        raw = normalized.get('path')
        if raw and not Path(raw).expanduser().is_absolute():
            cwd_candidate = self._path(raw)
            if not cwd_candidate.exists():
                project_candidate = self._path(str(self.context.project_root / raw))
                if project_candidate.exists():
                    normalized['path'] = str(project_candidate)
        return super().normalize_arguments(normalized)

    def execute(self, arguments: PathInput | dict[str, Any]) -> ToolExecutionResult:
        return self._execute_read(arguments)

    def execute_with_dependencies(self, arguments, run_dependency):
        return self._execute_read(arguments, run_dependency=run_dependency)

    def _execute_read(self, arguments, *, run_dependency=None) -> ToolExecutionResult:
        requested = arguments.path if isinstance(arguments, PathInput) else arguments["path"]
        path = self._path(requested)
        if not path.exists():
            filename = Path(requested).name
            matches, suggestions = [], []
            for candidate in _walk_files(self.context.workspace_root, self.boundary):
                if candidate.name.casefold() == filename.casefold():
                    matches.append(candidate)
                elif candidate.stem.casefold() == Path(filename).stem.casefold() and candidate.suffix.casefold() != Path(filename).suffix.casefold():
                    suggestions.append(candidate)
            def rank(candidate):
                try:
                    inside = candidate.is_relative_to(self.context.project_root)
                    stat = candidate.stat()
                    return (not inside, len(candidate.relative_to(self.context.workspace_root).parts), -stat.st_mtime, str(candidate).casefold())
                except (OSError, ValueError):
                    return (True, 999999, 0, str(candidate).casefold())
            matches = sorted(set(matches), key=rank)
            if not matches:
                return ToolExecutionResult(True, {'status': 'not_found', 'requested': filename,
                    'suggestions': [str(item) for item in sorted(set(suggestions), key=rank)[:3]],
                    'message': f"'{filename}' was not found in the workspace."})
            if len(matches) > 1:
                candidates = []
                for item in matches[:8]:
                    stat = item.stat()
                    candidates.append({'path': str(item), 'size': stat.st_size,
                                       'last_modified': datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()})
                result = {'status': 'ambiguous', 'candidates': candidates, 'total_count': len(matches)}
                if len(matches) > 8:
                    result['more'] = f'[{len(matches) - 8} more not shown]'
                return ToolExecutionResult(True, result)
            path = self._path(str(matches[0]), exists=True)
            if run_dependency is not None:
                return run_dependency('read_file', {'path': str(path)})
        if not path.is_file():
            raise ToolArgumentError("Only files up to 1 MB can be read")
        try:
            with path.open("rb") as source:
                contents = source.read(MAX_FILE_BYTES + 1)
            if len(contents) > MAX_FILE_BYTES:
                raise ToolArgumentError("Only files up to 1 MB can be read")
            text = contents.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            self.context.remember_file(path, read=True)
            return ToolExecutionResult(True, {"path": str(path), "content": text})
        except (OSError, UnicodeDecodeError) as exc:
            raise ToolExecutionError("Unable to read the requested text file") from exc


class CreateDirectoryTool(FilesystemTool):
    name = "create_directory"
    description = 'Create a single directory.'
    input_model = CreateDirectoryInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments: CreateDirectoryInput | dict[str, Any]) -> ToolExecutionResult:
        path = self._path(arguments.path if isinstance(arguments, CreateDirectoryInput) else arguments["path"])
        path.mkdir(exist_ok=False)
        self.context.remember_directory(path, created=True)
        return ToolExecutionResult(True, {"path": str(path), "status": "created"})


class CreateFileTool(FilesystemTool):
    name = "create_file"
    description = 'Create a new file, optionally with text. Fails if it already exists.'
    input_model = CreateFileInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments: CreateFileInput | dict[str, Any]) -> ToolExecutionResult:
        path = self._path(arguments.path if isinstance(arguments, CreateFileInput) else arguments["path"])
        content = arguments.content if isinstance(arguments, CreateFileInput) else arguments.get("content")
        expected = (content or "").encode("utf-8")
        if len(expected) > MAX_FILE_BYTES:
            raise ToolArgumentError("Files are limited to 1 MB")
        try:
            with path.open("xb") as destination:
                destination.write(expected)
        except FileExistsError:
            return ToolExecutionResult(False, error="The file already exists. Use write_file with approval to replace it.")
        except OSError:
            return ToolExecutionResult(False, error="Unable to create the requested file. Check the destination before retrying.")
        try:
            with path.open("rb") as saved:
                verified = saved.read(MAX_FILE_BYTES + 1) == expected
        except OSError:
            verified = False
        if not verified:
            return ToolExecutionResult(False, error="The file was opened for creation, but its saved contents could not be verified.")
        self.context.remember_file(path, created=True)
        return ToolExecutionResult(True, {"path": str(path), "status": "created", "created": True, "verified": True,
                                          "bytes_written": len(expected)})


class WriteFileTool(FilesystemTool):
    name = "write_file"
    description = 'Write text to a new or existing file.'
    input_model = WriteInput
    risk_level = RiskLevel.CONFIRM

    def preflight(self, arguments: dict[str, Any]) -> None:
        path = self._path(arguments["path"])
        if not path.parent.is_dir():
            raise ToolArgumentError("The destination parent directory does not exist")

    def confirmation_prompt(self, arguments: dict[str, Any]) -> str:
        action = "overwrite" if Path(arguments["path"]).exists() else "write to"
        content = arguments["content"]
        preview = content[:500]
        if len(content) > len(preview):
            preview += "\n[Preview truncated]"
        return f"This will {action}:\n    {arguments['path']}\n\nContent:\n    {preview}\n\nProceed? [y/N]"

    def execute(self, arguments: WriteInput | dict[str, Any]) -> ToolExecutionResult:
        path = self._path(arguments.path if isinstance(arguments, WriteInput) else arguments["path"])
        content = arguments.content if isinstance(arguments, WriteInput) else arguments["content"]
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise ToolArgumentError("Files are limited to 1 MB")
        path.write_text(content, encoding="utf-8")
        self.context.remember_file(path, modified=True)
        return ToolExecutionResult(True, {"path": str(path), "status": "written", "bytes_written": path.stat().st_size})


class CopyFileTool(FilesystemTool):
    name = "copy_file"
    description = 'Copy a file to a new path.'
    input_model = FilePairInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments: FilePairInput | dict[str, Any]) -> ToolExecutionResult:
        source = arguments.source if isinstance(arguments, FilePairInput) else arguments["source"]
        destination = arguments.destination if isinstance(arguments, FilePairInput) else arguments["destination"]
        source_path = self._path(source, exists=True)
        destination_path = self._path(destination)
        if not source_path.is_file() or destination_path.exists():
            raise ToolArgumentError("Copy requires an existing source file and a new destination")
        shutil.copyfile(source_path, destination_path)
        self.context.remember_file(destination_path, created=True)
        return ToolExecutionResult(True, {"source": str(source_path), "destination": str(destination_path), "status": "copied"})


class MoveFileTool(FilesystemTool):
    name = "move_file"
    description = 'Move a file to a new path.'
    input_model = FilePairInput
    risk_level = RiskLevel.CONFIRM

    def preflight(self, arguments: dict[str, Any]) -> None:
        self._path(arguments["source"], exists=True)
        if Path(arguments["destination"]).exists():
            raise ToolArgumentError("The destination already exists")

    def execute(self, arguments: FilePairInput | dict[str, Any]) -> ToolExecutionResult:
        source = arguments.source if isinstance(arguments, FilePairInput) else arguments["source"]
        destination = arguments.destination if isinstance(arguments, FilePairInput) else arguments["destination"]
        source_path = self._path(source, exists=True)
        destination_path = self._path(destination)
        if not source_path.is_file() or destination_path.exists():
            raise ToolArgumentError("Move requires an existing source file and a new destination")
        shutil.move(source_path, destination_path)
        self.context.forget_file(source_path)
        self.context.remember_file(destination_path, modified=True)
        return ToolExecutionResult(True, {"source": str(source_path), "destination": str(destination_path), "status": "moved"})


class RenameFileTool(MoveFileTool):
    name = "rename_file"
    description = 'Rename a file.'


class DeleteFileTool(FilesystemTool):
    name = "delete_file"
    description = 'Delete a single file.'
    input_model = PathInput
    risk_level = RiskLevel.HIGH

    def preflight(self, arguments: dict[str, Any]) -> None:
        self._path(arguments["path"], exists=True)

    def confirmation_prompt(self, arguments: dict[str, Any]) -> str:
        return f"This will permanently delete:\n    {arguments['path']}\n\nType CONFIRM DELETE"

    def execute(self, arguments: PathInput | dict[str, Any]) -> ToolExecutionResult:
        path = self._path(arguments.path if isinstance(arguments, PathInput) else arguments["path"], exists=True)
        if not path.is_file():
            raise ToolArgumentError("delete_file only accepts a regular file")
        path.unlink()
        if path.exists():
            return ToolExecutionResult(False, error="Deletion could not be verified.")
        self.context.forget_file(path)
        return ToolExecutionResult(True, {"path": str(path), "status": "deleted"})


def create_filesystem_tools(boundary: FilesystemBoundary, context: FilesystemContext | None = None) -> list[Tool]:
    return [
        ChangeDirectoryTool(boundary, context), ListDirectoryTool(boundary, context), SearchFilesTool(boundary, context), ReadFileTool(boundary, context),
        CreateDirectoryTool(boundary, context), CreateFileTool(boundary, context), WriteFileTool(boundary, context),
        CopyFileTool(boundary, context), MoveFileTool(boundary, context), RenameFileTool(boundary, context), DeleteFileTool(boundary, context),
    ]
