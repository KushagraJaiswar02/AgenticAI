"""Configurable filesystem boundary for JARVIS filesystem tools."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Iterator
from pathlib import Path

from app.errors import ApplicationError
from app.policy import PolicyDeniedError


class FilesystemBoundaryError(ApplicationError):
    """Raised when a resolved path is outside an allowed root."""


class ProtectedFileError(PolicyDeniedError):
    """Raised when a tool targets a protected workspace path."""


class TraversalLimit(FilesystemBoundaryError):
    """A traversal ended before it could inspect the entire workspace."""


PROTECTED_DIRECTORIES = frozenset({".git", ".ssh", ".aws", ".venv", ".pytest_cache"})
SEARCH_EXCLUDED_DIRS = frozenset({"node_modules", "venv", "__pycache__", "dist", "build", ".next", ".cache"})
MAX_SEARCH_ENTRIES = 10_000


def require_unprotected_file(path: Path) -> None:
    name = path.name.casefold().split(":", 1)[0].rstrip(" .")
    words = set(re.split(r"[^a-z0-9]+", name))
    if (
        name == ".env" or name.startswith(".env.")
        or words & {"key", "keys", "credential", "credentials", "keyfile", "keyring", "audit"}
        or name in {"id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"}
        or Path(name).suffix in {".key", ".pem", ".pfx", ".p12", ".kdbx"}
        or name.startswith(("jarvis_metrics.", "jarvis_prompts_debug."))
    ):
        raise ProtectedFileError("That file is protected and cannot be read or written.")


class FilesystemBoundary:
    def __init__(
        self, allowed_roots: list[str | Path], *, protected_paths: tuple[str | Path, ...] = (),
    ) -> None:
        if not allowed_roots:
            raise ValueError("At least one filesystem root is required")
        self._roots = tuple(self._real(path) for path in allowed_roots)
        self._protected_paths = tuple(self._real(path) for path in protected_paths)

    @property
    def roots(self) -> tuple[Path, ...]:
        return self._roots

    def resolve(self, value: str | Path, *, must_exist: bool = False) -> Path:
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = self._roots[0] / candidate
        resolved = self._real(candidate)
        roots = tuple(root for root in self._roots if self._is_within(resolved, root))
        if not roots:
            raise FilesystemBoundaryError("The requested path is outside JARVIS's allowed filesystem area")
        if must_exist and not resolved.exists():
            raise FilesystemBoundaryError(f"Path does not exist: {value}")
        return resolved

    def resolve_tool_path(self, value: str | Path, *, must_exist: bool = False) -> Path:
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = self._roots[0] / candidate
        lexical = Path(os.path.abspath(candidate))
        if not any(self._is_within(lexical, root) for root in self._roots):
            raise FilesystemBoundaryError("The requested path is outside JARVIS's allowed filesystem area")
        resolved = self.resolve(candidate)
        for path in (lexical, resolved):
            if any(self._is_within(path, protected) for protected in self._protected_paths):
                raise ProtectedFileError("That path is protected and cannot be accessed.")
            for root in self._roots:
                if self._is_within(path, root):
                    for part in path.relative_to(root).parts:
                        if part.casefold() in PROTECTED_DIRECTORIES:
                            raise ProtectedFileError("That directory is protected and cannot be accessed.")
                        require_unprotected_file(Path(part))
        if must_exist and not resolved.exists():
            raise FilesystemBoundaryError(f"Path does not exist: {value}")
        return resolved

    def walk(self, root: Path, *, seconds: float = 10.0) -> Iterator[tuple[Path, bool]]:
        """Yield allowed entries with a single deadline and entry budget."""
        pending = [self.resolve_tool_path(root)]
        deadline = time.monotonic() + seconds
        seen = 0
        while pending:
            if time.monotonic() >= deadline:
                raise TraversalLimit("Workspace search exceeded the 10-second limit; no file was selected")
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if time.monotonic() >= deadline:
                        raise TraversalLimit("Workspace search exceeded the 10-second limit; no file was selected")
                    seen += 1
                    if seen > MAX_SEARCH_ENTRIES:
                        raise TraversalLimit("Workspace search reached the entry limit; traversal is incomplete")
                    try:
                        path = self.resolve_tool_path(Path(entry.path), must_exist=True)
                        if path.is_dir():
                            if entry.name.casefold() in SEARCH_EXCLUDED_DIRS or entry.is_symlink() or Path(entry.path).is_junction():
                                continue
                            pending.append(path)
                            yield path, True
                        elif path.is_file():
                            yield path, False
                    except (FilesystemBoundaryError, ProtectedFileError, OSError):
                        continue

    @staticmethod
    def _real(path: str | Path) -> Path:
        return Path(os.path.realpath(os.path.abspath(os.fspath(path))))

    @staticmethod
    def _is_within(path: Path, root: Path) -> bool:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            return False
