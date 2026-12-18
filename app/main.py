"""JARVIS V0.1 terminal entry point."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx

from app.config import ConfigurationError, load_settings
from app.database import Database
from app.errors import ApplicationError, LLMProviderError, UnexpectedApplicationError
from app.input import read_input
from app.logging_config import configure_logging
from app.orchestrator import Orchestrator
from app.research_checkpoints import CHECKPOINT_PATH, ResearchCheckpoints
from app.provider_factory import create_llm_provider
from app.provider_failures import ProviderUnavailableError
from app.response import render_response
from app.tools import (
    CalculatorTool,
    DateTool,
    OpenApplicationTool,
    SystemInfoTool,
    TimeTool,
    ToolRegistry,
    WeatherTool,
)
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.filesystem_context import FilesystemContext
from app.browser_context import BrowserContext
from app.browser_tools import create_browser_tools
from app.youtube_tools import create_youtube_tools
from app.session import ConversationState
from app.youtube.service import YouTubeService
from app.youtube.rating_tools import LikeTool, DislikeTool, ClearRatingTool
from app.youtube.discover import DiscoverTool
from app.youtube.perception import PerceptionTool
from app.youtube.tools import OpenChannelTool, LatestTool, PlaylistsTool, PlayTool
from app.youtube.media_tools import create_media_tools


def _log_ollama_status(settings, logger) -> None:
    """Probe the configured endpoint without starting Ollama or downloading models."""
    try:
        with httpx.Client(timeout=1.0, trust_env=False) as client:
            response = client.get(settings.ollama_base_url.rstrip("/") + "/api/tags")
            response.raise_for_status()
            body = response.json()
        models = [item.get("name") for item in body.get("models", []) if isinstance(item, dict)] if isinstance(body, dict) else []
        models = [name for name in models if isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,120}", name)][:30]
        logger.info("Ollama reachable=yes models=%s", ",".join(models) or "none")
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        logger.info("Ollama reachable=no models=unknown")


def main() -> int:
    logger = configure_logging()
    try:
        settings = load_settings()
        boundary = FilesystemBoundary(
            list(settings.filesystem_allowed_roots),
            protected_paths=(Path(__file__).resolve().parents[1] / "logs", Path.cwd() / "jarvis.db"),
        )
        logger.warning("Filesystem workspace=%s allowed_roots=%s", settings.jarvis_workspace, "; ".join(map(str, boundary.roots)))
        filesystem_context = FilesystemContext.create(settings.jarvis_workspace, boundary, settings.project_root)
        if not settings.network_disabled:
            _log_ollama_status(settings, logger)
        Database(settings.database_url)
        llm_provider = create_llm_provider(settings)
    except ConfigurationError as exc:
        logger.error("Configuration error: %s", exc)
        return 1
    except ApplicationError as exc:
        logger.error("Application startup failed: %s", exc)
        return 1

    browser_context = BrowserContext()
    state = ConversationState(filesystem_context=filesystem_context, browser_context=browser_context)
    youtube_tools = create_youtube_tools(None if settings.offline_mode or settings.network_disabled else settings.youtube_data_api_key)
    youtube_service = YouTubeService(youtube_tools[0].api)
    tool_registry = ToolRegistry(
        [
            WeatherTool(),
            TimeTool(),
            DateTool(),
            CalculatorTool(),
            SystemInfoTool(),
            OpenApplicationTool(),
            *create_filesystem_tools(boundary, filesystem_context),
            *create_browser_tools(browser_context),
            *youtube_tools,
            DiscoverTool(youtube_service.api),
            PerceptionTool(state.youtube, youtube_service.api),
            OpenChannelTool(youtube_service, state.youtube),
            LatestTool(youtube_service, state.youtube),
            PlaylistsTool(youtube_service, state.youtube),
            PlayTool(youtube_service, state.youtube),
            LikeTool(state.youtube, youtube_service.api),
            DislikeTool(state.youtube, youtube_service.api),
            ClearRatingTool(state.youtube, youtube_service.api),
            *create_media_tools(state.youtube, youtube_service.api),
        ],
        network_disabled=settings.network_disabled,
    )
    orchestrator = Orchestrator(
        llm_provider, tool_registry=tool_registry, logger=logger,
        confirmation_callback=lambda prompt: input(f"JARVIS: {prompt}\n> "),
        state=state, research_limits=getattr(settings, "research_limits", None),
        research_checkpoints=ResearchCheckpoints(CHECKPOINT_PATH),
    )

    try:
        return _run_cli_loop(orchestrator, logger)
    finally:
        state.close()
        browser_context.close()


def _run_cli_loop(orchestrator: Orchestrator, logger: logging.Logger) -> int:
    print("JARVIS V0.1. Type 'exit' or 'quit' to stop.")
    while True:
        try:
            message = read_input()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not message:
            continue
        if message.lower() in {"exit", "quit"}:
            return 0
        try:
            print(render_response(orchestrator.process(message)))
        except ProviderUnavailableError as exc:
            print(f"JARVIS: {exc}")
        except LLMProviderError:
            print("JARVIS: I could not process that request.")
        except UnexpectedApplicationError as exc:
            logger.error("Request failed (%s)", type(exc).__name__)
            print("JARVIS: I could not process that request.")
        except ApplicationError as exc:
            logger.error("Request failed (%s)", type(exc).__name__)
            print(f"JARVIS: {exc}")


if __name__ == "__main__":
    raise SystemExit(main())
