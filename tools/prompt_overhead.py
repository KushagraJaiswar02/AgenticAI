"""Measure Gemini token overhead using the provider's count_tokens API."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from google import genai
from google.genai import types
from app.config import load_settings
from app.browser_research import PLAN_INSTRUCTION
from app.browser_context import BrowserContext
from app.browser_tools import create_browser_tools
from app.filesystem_context import FilesystemContext
from app.filesystem_security import FilesystemBoundary
from app.filesystem_tools import create_filesystem_tools
from app.gemini_provider import GeminiProvider
from app.orchestrator import Orchestrator
from app.tools import ToolRegistry, WeatherTool, TimeTool, DateTool, CalculatorTool, SystemInfoTool, OpenApplicationTool
from app.youtube_tools import create_youtube_tools
from app.youtube.service import YouTubeService
from app.youtube.state import YouTubeState
from app.youtube.tools import OpenChannelTool, LatestTool, PlaylistsTool, PlayTool


def schemas(settings):
    boundary = FilesystemBoundary(list(settings.filesystem_allowed_roots))
    context = FilesystemContext.create(settings.jarvis_workspace, boundary, settings.project_root)
    youtube = create_youtube_tools(None if settings.offline_mode else settings.youtube_data_api_key)
    service, state = YouTubeService(youtube[0].api), YouTubeState()
    registry = ToolRegistry([WeatherTool(), TimeTool(), DateTool(), CalculatorTool(), SystemInfoTool(), OpenApplicationTool(),
        *create_filesystem_tools(boundary, context), *create_browser_tools(BrowserContext()), *youtube,
        OpenChannelTool(service, state), LatestTool(service, state), PlaylistsTool(service, state), PlayTool(service, state)])
    return GeminiProvider._to_tool_declarations(Orchestrator(None, tool_registry=registry)._provider_tool_definitions())


def main():
    settings = load_settings()
    if not settings.gemini_api_key:
        print('Gemini API key is not configured', file=sys.stderr); return 1
    client = genai.Client(api_key=settings.gemini_api_key)
    def count(contents, config=None):
        return client.models.count_tokens(model=settings.gemini_model, contents=contents, config=config).total_tokens
    try:
        base = count('hello')
    except Exception as exc:
        print(f'Bare hello: unverified ({type(exc).__name__})', file=sys.stderr)
        return 1
    print('Bare hello:', base)
    print('Default Gemini system instruction: 0 (JARVIS sends none on a normal request)')
    cases = [
        ('Research planner system instruction alone', 'hello', types.CountTokensConfig(system_instruction=PLAN_INSTRUCTION), True),
        ('Tool schemas alone', 'hello', types.CountTokensConfig(tools=[types.Tool(function_declarations=schemas(settings))]), True),
        ('Research planner request including its instruction', 'Research three AI companies, visit their websites, compare their products, save a report.', types.CountTokensConfig(system_instruction=PLAN_INSTRUCTION), False),
    ]
    for label, contents, config, subtract_base in cases:
        try:
            result = count(contents, config)
            print(f'{label}: {result - base if subtract_base else result}')
        except Exception as exc:
            print(f'{label}: unverified ({type(exc).__name__}: {exc})')
    print('count_tokens quota impact: unverified for this project.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
