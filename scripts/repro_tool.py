"""Reproduce controlled browser calls without creating an LLM provider."""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.browser_context import BrowserContext
from app.browser_navigation import BrowserRequest, active_browser_request
from app.browser_tools import create_browser_tools
from app.tools import ToolRegistry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("open_url", "youtube-channel"))
    parser.add_argument("target")
    args = parser.parse_args()
    if args.mode == "youtube-channel":
        handle = args.target.removeprefix("@")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", handle):
            parser.error("invalid channel handle")
        url = "https://www.youtube.com/@" + handle
    else:
        url = args.target

    context = BrowserContext()
    registry = ToolRegistry(create_browser_tools(context))
    request = BrowserRequest()
    token = active_browser_request.set(request)
    try:
        if args.mode == "youtube-channel":
            opened = registry.execute("open_browser", {})
            print("open_browser result:", json.dumps(opened.as_dict(), ensure_ascii=False))
        result = registry.execute("open_url", {"url": url})
        print("open_url result:", json.dumps(result.as_dict(), ensure_ascii=False))
        audit = next((x for x in reversed(registry.audit_logger.records) if x.get("tool_name") == "open_url"), {})
        print("tool policy decision:", audit.get("policy_decision", "unavailable"))
        guard = getattr(context._backend, "_navigation", None)
        print("navigation authorization failure:", str(guard.failure) if guard and guard.failure else "unavailable")
        data = result.data or {}
        print("final URL:", data.get("url") or "unavailable")
        print("HTTP status:", data.get("http_status") if data.get("http_status") is not None else "unavailable")
    finally:
        request.finished = True
        active_browser_request.reset(token)
        context.close()


if __name__ == "__main__":
    main()
