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
from app.metrics import estimate
from app.orchestrator import Orchestrator
from app.tools import ToolRegistry, WeatherTool, TimeTool, DateTool, CalculatorTool, SystemInfoTool, OpenApplicationTool
from app.youtube_tools import create_youtube_tools
from app.youtube.service import YouTubeService
from app.youtube.state import YouTubeState
from app.youtube.tools import OpenChannelTool, LatestTool, PlaylistsTool, PlayTool
from app.youtube.discover import DiscoverTool
from app.youtube.media_tools import create_media_tools
from app.youtube.perception import PerceptionTool
from app.youtube.rating_tools import LikeTool, DislikeTool, ClearRatingTool


SYSTEM_TOOLS = {tool.name for tool in (WeatherTool, TimeTool, DateTool, CalculatorTool, SystemInfoTool, OpenApplicationTool)}
MEDIA_CONTROLS = {'youtube_status', 'youtube_pause', 'youtube_resume', 'youtube_seek'}


def definitions(settings):
    boundary = FilesystemBoundary(list(settings.filesystem_allowed_roots))
    context = FilesystemContext.create(settings.jarvis_workspace, boundary, settings.project_root)
    youtube = create_youtube_tools(None if settings.offline_mode else settings.youtube_data_api_key)
    service, state = YouTubeService(youtube[0].api), YouTubeState()
    filesystem = create_filesystem_tools(boundary, context)
    browser = create_browser_tools(BrowserContext())
    groups = {tool.name: 'filesystem' for tool in filesystem}
    groups.update({tool.name: 'browser' for tool in browser})
    registry = ToolRegistry([WeatherTool(), TimeTool(), DateTool(), CalculatorTool(), SystemInfoTool(), OpenApplicationTool(),
        *filesystem, *browser, *youtube, DiscoverTool(service.api), PerceptionTool(state, service.api),
        OpenChannelTool(service, state), LatestTool(service, state), PlaylistsTool(service, state), PlayTool(service, state),
        LikeTool(state, service.api), DislikeTool(state, service.api), ClearRatingTool(state, service.api),
        *create_media_tools(state, service.api)])
    return Orchestrator(None, tool_registry=registry)._provider_tool_definitions(), registry.definitions(), groups


def schemas(settings):
    return GeminiProvider._to_tool_declarations(definitions(settings)[0])


def print_catalog(settings):
    tools, registered, groups = definitions(settings)
    prefix = []
    rows = []
    for tool in tools:
        before = estimate(prefix)
        prefix.append(tool)
        rows.append((estimate(prefix) - before, tool.name, True))
    sent = {tool.name for tool in tools}
    rows.extend((estimate([tool]), tool.name, False) for tool in registered if tool.name not in sent)
    print('| Tool | Estimated schema tokens (Gemini metrics) | Group | In normal catalog |')
    print('| --- | ---: | --- | --- |')
    for tokens, name, included in sorted(rows, key=lambda row: (-row[0], row[1])):
        group = 'system' if name in SYSTEM_TOOLS | MEDIA_CONTROLS else groups.get(name)
        group = group or ('youtube' if name.startswith('youtube_') else 'other')
        print(f'| {name} | {tokens} | {group} | {"Yes" if included else "No"} |')
    print(f'| **Total sent ({len(tools)} tools)** | **{estimate(prefix)}** | | |')


def main():
    settings = load_settings()
    if sys.argv[1:] == ['--catalog']:
        print_catalog(settings)
        return 0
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
