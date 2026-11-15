"""Configurable filesystem boundary for JARVIS filesystem tools."""

from __future__ import annotations

import os
import re
from pathlib import Path

from app.errors import ApplicationError
from app.policy import PolicyDeniedError


class FilesystemBoundaryError(ApplicationError):
    """Raised when a resolved path is outside an allowed root."""


class ProtectedFileError(PolicyDeniedError):
    """Raised when a read or write targets a protected filename."""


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
    def __init__(self, allowed_roots: list[str | Path]) -> None:
        if not allowed_roots:
            raise ValueError("At least one filesystem root is required")
        self._roots = tuple(self._real(path) for path in allowed_roots)

    @property
    def roots(self) -> tuple[Path, ...]:
        return self._roots

    def resolve(self, value: str | Path, *, must_exist: bool = False) -> Path:
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = self._roots[0] / candidate
        resolved = self._real(candidate)
        if not any(self._is_within(resolved, root) for root in self._roots):
            raise FilesystemBoundaryError("The requested path is outside JARVIS's allowed filesystem area")
        if must_exist and not resolved.exists():
            raise FilesystemBoundaryError(f"Path does not exist: {value}")
        return resolved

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
