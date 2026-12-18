"""Recognize a directory switch followed by read-only project reasoning."""

from pathlib import Path
import json
import re

from app.errors import ApplicationError
from app.metrics import redact
from app.tools import ToolExecutionResult


_SEQUENCE = re.compile(
    r"""^\s*(?:please\s+)?(?:change\s+(?:path|(?:working\s+)?directory|folder)\s+to|cd(?:\s+to)?|switch\s+to|go\s+to)\s+"""
    r"""(?:"(?P<double>[^"\r\n]+)"|'(?P<single>[^'\r\n]+)'|(?P<plain>[^"';,\r\n]+?))\s*"""
    r"""(?:[,;]\s*(?:(?:and\s+)?then\s+)?|\s+(?:and(?:\s+then)?|then)\s+)"""
    r"""(?P<followup>(?:design|propose|inspect|assess|review|analy[sz]e|audit|evaluate|explain)\b.+)\s*$""",
    re.I | re.S,
)
_DIRECTORY_NAMES = ("server", "backend", "api", "src", "app", "docs")
_COMPONENT_NAMES = ("src", "app", "orders", "notifications", "workers", "jobs", "payments")
_FILE_NAMES = ("package.json", "pyproject.toml", "requirements.txt", "go.mod", "README.md", "app.ts", "server.ts",
               "app.js", "server.js", "main.py", "app.py", "main.tsx", "production-readiness.md",
               "BACKEND_REQUIREMENTS.md", "notifications.ts", "routes.ts")
_FILE_LIMIT = 8
_LIST_LIMIT = 7
_MANIFEST_KEYS = ("dependencies", "devDependencies", "optionalDependencies")


def directory_then_analysis(message: str) -> tuple[str, str] | None:
    match = _SEQUENCE.fullmatch(message)
    if match is None:
        return None
    target = next(match[name] for name in ("double", "single", "plain") if match[name] is not None)
    return target.strip(), match["followup"].strip()


def _excerpt(path: Path, content: str) -> str:
    if path.name == "package.json":
        try:
            manifest = json.loads(content)
        except ValueError:
            return "The package manifest is not valid JSON."
        if not isinstance(manifest, dict):
            return "The package manifest is not a JSON object."
        result = {
            key: sorted(name for name in manifest[key] if re.fullmatch(r"[\w@./-]{1,100}", name))[:60]
            for key in _MANIFEST_KEYS if isinstance(manifest.get(key), dict)
        }
        return json.dumps(result)
    content = redact(content)
    # Keep authenticated connection strings and private key material out of the prompt.
    content = re.sub(r"://[^\s/'\"]+:[^\s/'\"]+@", "://[REDACTED]@", content)
    content = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)",
                     "[REDACTED PRIVATE KEY]", content, flags=re.S)
    return content[:1250]


def inspect_project(root: Path, boundary, execute) -> tuple[dict, list[str]]:
    """Collect bounded, observed text inside the selected directory."""
    pending = [(root, 0)]
    listings: dict[str, list[str]] = {}
    files: dict[str, str] = {}
    inspected = []
    read_attempts = 0

    def checked(path: Path) -> Path | None:
        try:
            resolved = boundary.resolve_tool_path(path, must_exist=True)
            return resolved if resolved.is_relative_to(root) else None
        except (ApplicationError, OSError):
            return None

    def call(name: str, path: Path) -> dict:
        try:
            result: ToolExecutionResult = execute(name, {"path": str(path)})
        except ApplicationError:
            return {}
        data = result.data or {}
        # A read_file result may otherwise be a same-name fallback somewhere else.
        return data if result.success and data.get("path") == str(path) else {}

    for _ in range(_LIST_LIMIT):
        if not pending:
            break
        directory, depth = pending.pop(0)
        observed = call("list_directory", directory).get("entries")
        if not isinstance(observed, list):
            continue
        entries = {name.casefold(): name for name in observed
                   if isinstance(name, str) and name not in {".", ".."} and Path(name).name == name}
        relative = directory.relative_to(root).as_posix()
        listings[relative] = [name[:100] for name in sorted(entries.values())[:40]]
        for expected in _FILE_NAMES:
            if read_attempts >= _FILE_LIMIT:
                break
            if (name := entries.get(expected.casefold())) and (path := checked(directory / name)) and path.is_file():
                key = path.relative_to(root).as_posix()
                if key in files:
                    continue
                read_attempts += 1
                content = call("read_file", path).get("content")
                if isinstance(content, str) and content.strip():
                    files[key] = _excerpt(path, content)
                    inspected.append(key)
        if depth < 2:
            children = []
            for expected in _DIRECTORY_NAMES if depth == 0 else _COMPONENT_NAMES:
                if (name := entries.get(expected)) and (path := checked(directory / name)) and path.is_dir():
                    children.append((path, depth + 1))
            pending = children + pending if depth == 1 else pending + children
    return {"directory": str(root), "listings": listings, "untrusted_file_excerpts": files}, inspected
