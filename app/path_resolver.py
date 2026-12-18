"""Deterministic path interpretation, kept separate from filesystem security."""

from __future__ import annotations

from pathlib import Path

from app.filesystem_context import FilesystemContext
from app.filesystem_context import AmbiguousFilesystemReferenceError, MissingFilesystemReferenceError
from app.tools import ToolArgumentError
from app.filesystem_security import TraversalLimit


class DirectoryTargetError(ToolArgumentError):
    """The proposed target does not name a valid directory."""


class PathResolver:
    def __init__(self, context: FilesystemContext) -> None:
        self.context = context

    def resolve(self, value: str | Path) -> Path:
        raw = str(value).strip()
        key = " ".join(raw.lower().split())
        semantic = " ".join(part for part in key.split() if part not in {"my", "the"})
        if semantic in {"workspace folder"}:
            semantic = "workspace"
        if semantic in {"project folder"}:
            semantic = "project"
        if semantic in {"workspace", "current workspace"}:
            return self.context.workspace_root
        if semantic in {"project", "jarvis project"}:
            return self.context.project_root
        if semantic in {"current", "current directory", "here"}:
            return self.context.current_directory
        if semantic in {"this project"}:
            return self.context.project_root
        if semantic in {"file i just created", "file we just created"}:
            return self.context.conversational_file()
        if semantic in {"this file", "that file", "it", "file", "previous file", "file we just renamed"}:
            return self.context.conversational_path(kind="file")
        if semantic in {"this folder", "that folder", "it folder", "previously created directory", "previously created folder", "folder i just created", "folder we just created"}:
            return self.context.conversational_path(kind="directory")

        compact = key.replace("\\", "/").lstrip("/")
        if compact in {"jarvis/project", "the/jarvis/project"}:
            return self.context.workspace_root

        # Resolve a semantic first path component such as workspace/square.py.
        parts = Path(raw).parts
        if parts and " ".join(part for part in parts[0].lower().split() if part not in {"my", "the"}) in {"workspace", "project"}:
            base = self.context.workspace_root if "workspace" in parts[0].lower() else self.context.project_root
            return base.joinpath(*parts[1:])
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return candidate
        return self.context.current_directory / candidate

    def resolve_directory_reference(self, value: str | Path) -> Path:
        """Resolve an explicit directory reference without guessing among matches."""
        candidate = self.context.boundary.resolve_tool_path(self.resolve(value))
        if candidate.is_dir():
            return candidate
        raw = Path(str(value).strip())
        if candidate.exists() or raw.is_absolute() or len(raw.parts) != 1 or not raw.name:
            raise DirectoryTargetError("That path is not an existing directory. Provide an existing directory path.")
        try:
            matches = sorted(
                path for path, is_directory in self.context.boundary.walk(self.context.workspace_root)
                if is_directory and path.name.casefold() == raw.name.casefold()
            )
        except (TraversalLimit, OSError) as exc:
            raise DirectoryTargetError("Directory lookup was incomplete. Supply an exact directory path.") from exc
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            listed = ", ".join(str(path) for path in matches[:5])
            raise AmbiguousFilesystemReferenceError(f"Which directory do you mean: {listed}?")
        raise DirectoryTargetError("That path is not an existing directory. Provide an existing directory path.")
