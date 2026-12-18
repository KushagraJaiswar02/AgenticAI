"""Small, policy-enforced browser tools for Phase 2 V0.1."""

from __future__ import annotations

from typing import Annotated, Any, Callable
from urllib.parse import quote_plus, unquote, urlsplit

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.browser_context import BrowserContext
from app.browser_observation import (
    DEFAULT_CONTENT_CHARS, DEFAULT_RENDER_WAIT_MS, MAX_CONTENT_CHARS, MAX_RENDER_WAIT_MS, MAX_RESEARCH_TOPICS,
    MAX_SCAN_OFFSET,
)
from app.browser_security import BlockedBrowserDestination, InvalidBrowserURL, validate_browser_url
from app.policy import ConfirmationRequiredError, RiskLevel
from app.tools import Tool, ToolExecutionResult, UnknownToolError
from app.research_budget import active_research


SEARCH_INTERSTITIAL_STATUSES = frozenset({"blocked", "consent_required"})


class OpenBrowserInput(BaseModel):
    browser: str = Field(default="brave", description="Supported browser: brave.")


class OpenUrlInput(BaseModel):
    url: str = Field(description="Absolute HTTP or HTTPS URL.")


class SearchWebInput(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=300,
        description="Search terms.",
    )
    engine: str = Field(
        default="duckduckgo",
        description="duckduckgo or google.",
    )

    @model_validator(mode="after")
    def require_non_whitespace_query(self) -> "SearchWebInput":
        if not self.query.strip():
            raise ValueError("Search query must not be empty")
        return self


class EmptyBrowserInput(BaseModel):
    """Input schema for browser state queries."""


class PageContentInput(BaseModel):
    max_chars: int = Field(
        default=DEFAULT_CONTENT_CHARS, ge=1, le=MAX_CONTENT_CHARS, strict=True,
    )
    wait_ms: int = Field(
        default=DEFAULT_RENDER_WAIT_MS, ge=0, le=MAX_RENDER_WAIT_MS, strict=True,
        description="Page render grace period.",
    )
    topics: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=MAX_RESEARCH_TOPICS,
        description="One search phrase per requested topic or section.",
    )
    continue_research: bool = Field(
        default=False, strict=True,
        description="Set true to find links or continue to another source after this read.",
    )
    scan_offset: int = Field(
        default=0, ge=0, le=MAX_SCAN_OFFSET, strict=True,
        description="Use the returned next_scan_offset to scan another section.",
    )


def _valid_url(value: str) -> bool:
    try:
        validate_browser_url(value)
    except (InvalidBrowserURL, BlockedBrowserDestination):
        return False
    return True


def normalize_url(value: str) -> str:
    """Add HTTPS only to scheme-less dotted hostnames."""
    if not value.startswith("/") and "://" not in value and "." in value.partition("/")[0]:
        return f"https://{value}"
    return value


class BrowserTool(Tool):
    context: BrowserContext

    def __init__(self, context: BrowserContext) -> None:
        self.context = context

    def _navigate(
        self, url: str,
        run_dependency: Callable[[str, dict[str, Any]], ToolExecutionResult] | None = None,
    ) -> dict[str, Any]:
        if run_dependency is not None and _valid_url(url) and not self.context.has_running_browser():
            try:
                opened = run_dependency("open_browser", {})
            except ConfirmationRequiredError:
                error = "Opening the browser requires confirmation. Open it explicitly first."
            except UnknownToolError:
                error = "The browser initialization tool is unavailable"
            else:
                if opened.success:
                    return self.context.open_url(url)
                error = opened.error or "Browser could not be opened"
            return {"status": "browser_launch_failed", "error": error}
        return self.context.open_url(url)


class OpenBrowserTool(BrowserTool):
    name = "open_browser"
    description = 'Open the controlled Brave browser.'
    input_model = OpenBrowserInput
    risk_level = RiskLevel.LOW

    def execute(self, arguments: OpenBrowserInput | dict[str, Any]) -> ToolExecutionResult:
        browser = arguments.browser if isinstance(arguments, OpenBrowserInput) else arguments.get("browser", "brave")
        if browser != "brave":
            data = {"status": "failed", "error": "Browser is not allowlisted"}
        else:
            data = self.context.open_browser(browser)
        return ToolExecutionResult(data.get("status") == "opened", data=data, error=data.get("error"))


class OpenUrlTool(BrowserTool):
    name = "open_url"
    description = 'Navigate to a user-supplied or observed page URL in the controlled browser.'
    input_model = OpenUrlInput
    risk_level = RiskLevel.LOW

    def execute(
        self, arguments: OpenUrlInput | dict[str, Any], *,
        run_dependency: Callable[[str, dict[str, Any]], ToolExecutionResult] | None = None,
    ) -> ToolExecutionResult:
        raw_url = arguments.url if isinstance(arguments, OpenUrlInput) else str(arguments["url"])
        data = self._navigate(normalize_url(raw_url), run_dependency)
        return ToolExecutionResult(data.get("status") == "navigated", data=data, error=data.get("error"))

    def execute_with_dependencies(
        self, arguments: OpenUrlInput,
        run_dependency: Callable[[str, dict[str, Any]], ToolExecutionResult],
    ) -> ToolExecutionResult:
        return self.execute(arguments, run_dependency=run_dependency)


class SearchWebTool(BrowserTool):
    name = "search_web"
    description = 'Open web search results in the controlled browser; use get_page_content to read them.'
    input_model = SearchWebInput
    risk_level = RiskLevel.LOW
    _SEARCH_URLS = {
        "google": "https://www.google.com/search?q={}",
        "duckduckgo": "https://duckduckgo.com/?q={}",
        "duckduckgo_html": "https://html.duckduckgo.com/html/?q={}",
    }

    @staticmethod
    def _interstitial_status(url: str, title: str | None) -> str | None:
        parsed = urlsplit(url)
        segments = {part.casefold() for part in unquote(parsed.path).split("/") if part}
        heading = " ".join((title or "").casefold().split()).rstrip(".!?")
        if "sorry" in segments or heading in {
            "verify you are human", "verify that you are human", "robot check", "unusual traffic", "just a moment",
        }:
            return "blocked"
        if (
            (parsed.hostname or "").startswith("consent.")
            or segments & {"consent", "cookie-consent", "privacy-consent"}
            or heading in {"before you continue", "cookie consent", "consent required", "your privacy choices"}
            or heading.startswith("before you continue to ")
        ):
            return "consent_required"
        return None

    def execute_with_dependencies(
        self, arguments: SearchWebInput,
        run_dependency: Callable[[str, dict[str, Any]], ToolExecutionResult],
    ) -> ToolExecutionResult:
        return self.execute(arguments, run_dependency=run_dependency)

    def execute(
        self, arguments: SearchWebInput | dict[str, Any], *,
        run_dependency: Callable[[str, dict[str, Any]], ToolExecutionResult] | None = None,
    ) -> ToolExecutionResult:
        query = arguments.query if isinstance(arguments, SearchWebInput) else str(arguments["query"])
        engine = arguments.engine if isinstance(arguments, SearchWebInput) else str(arguments.get("engine", "duckduckgo"))
        template = self._SEARCH_URLS.get(engine)
        if engine == "duckduckgo_html" and active_research.get() is None:
            template = None
        if template is None:
            error = "Search engine must be 'google' or 'duckduckgo'"
            data = {"status": "invalid_engine", "error": error}
            return ToolExecutionResult(False, data=data, error=error)
        search_url = template.format(quote_plus(query))
        data = self._navigate(search_url, run_dependency)
        if data.get("status") in {"navigated", "http_error"}:
            status = self._interstitial_status(data.get("url", ""), data.get("title"))
            if status in SEARCH_INTERSTITIAL_STATUSES:
                error = (
                    "The search engine showed a verification page instead of results"
                    if status == "blocked"
                    else "The search engine requires consent in the browser before showing results"
                )
                if data.get("http_status") == 429 and data.get("error"):
                    error += ". " + data["error"]
                data = {**data, "status": status, "error": error}
                return ToolExecutionResult(False, data=data, error=error)
        if data.get("status") == "navigated":
            data = {**data, "note": "Results page opened. Use get_page_content to read visible content if needed."}
            if active_research.get() is not None:
                data["sources"] = self.context.discover_search_sources(engine, search_url)
                data["search_status"] = "results" if data["sources"] else "no_verified_results"
        return ToolExecutionResult(data.get("status") == "navigated", data=data, error=data.get("error"))


class GetCurrentPageTool(BrowserTool):
    name = "get_current_page"
    description = "Get the current browser page URL and title."
    input_model = EmptyBrowserInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: EmptyBrowserInput | dict[str, Any]) -> ToolExecutionResult:
        del arguments
        data = self.context.current_page()
        return ToolExecutionResult(data.get("status") == "available", data=data, error=data.get("error"))


class GetPageContentTool(BrowserTool):
    name = "get_page_content"
    description = 'Read visible text on the current page and find excerpts for requested topics.'
    input_model = PageContentInput
    risk_level = RiskLevel.SAFE

    def execute(self, arguments: PageContentInput | dict[str, Any]) -> ToolExecutionResult:
        args = arguments if isinstance(arguments, PageContentInput) else PageContentInput.model_validate(arguments)
        data = self.context.get_page_content(
            args.max_chars, args.wait_ms, topics=args.topics, discover_links=args.continue_research or bool(args.topics),
            **({"scan_offset": args.scan_offset} if args.scan_offset else {}),
        )
        return ToolExecutionResult(data["status"] in {"available", "empty"}, data=data, error=data.get("error"))


def create_browser_tools(context: BrowserContext | None = None) -> list[Tool]:
    context = context or BrowserContext()
    return [
        OpenBrowserTool(context), OpenUrlTool(context), GetCurrentPageTool(context),
        SearchWebTool(context), GetPageContentTool(context),
    ]
