"""Narrow launcher for canonical, locally constructed YouTube URLs."""
import os
import logging
import re
import subprocess
from app.tools import OpenApplicationTool
from app.youtube_identity import VIDEO_ID
from app.youtube.service import CHANNEL, PLAYLIST

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def build_url(kind, identifier, playlist=None):
    """Build every permitted YouTube destination exclusively from validated IDs."""
    if kind == "channel":
        if not CHANNEL.fullmatch(identifier) or playlist is not None:
            raise ValueError("Invalid channel ID")
        return "https://www.youtube.com/channel/" + identifier
    if kind == "video":
        if identifier.startswith("-") or not VIDEO_ID.fullmatch(identifier) or (playlist is not None and not PLAYLIST.fullmatch(playlist)):
            raise ValueError("Invalid video or playlist ID")
        return "https://www.youtube.com/watch?v=" + identifier + ("&list=" + playlist if playlist else "")
    raise ValueError("Invalid YouTube destination")


def channel_url(identifier):
    return build_url("channel", identifier)


def video_url(identifier, playlist=None):
    return build_url("video", identifier, playlist)


def launch(url, open_in, *, tool_name="youtube_launcher"):
    kind = "playlist" if "&list=" in url else ("channel" if "/channel/" in url else "video")
    outcome = "failed"
    try:
        if not re.fullmatch(r"https://www\.youtube\.com/(?:channel/UC[A-Za-z0-9_-]{22}|watch\?v=[A-Za-z0-9_][A-Za-z0-9_-]{10}(?:&list=[A-Za-z0-9][A-Za-z0-9_-]{1,127})?)", url):
            raise ValueError("Invalid YouTube URL")
        if open_in == "app":
            if not os.path.isfile(CHROME):
                raise OSError("Chrome was not found for the YouTube app window.")
            argv = [CHROME, "--app=" + url]
        elif open_in == "brave":
            executable = OpenApplicationTool._find_executable("brave")
            if not executable:
                raise OSError("Brave was not found.")
            argv = [executable, url]
        else:
            raise ValueError("Invalid destination")
        subprocess.Popen(argv, shell=False)
        outcome = "started"
    finally:
        # Only allow fixed labels in logs; no URLs, IDs, or command line.
        safe_tool = tool_name if tool_name in {"youtube_open_channel", "youtube_play"} else "youtube_launcher"
        safe_destination = open_in if open_in in {"app", "brave"} else "invalid"
        logging.getLogger("jarvis.youtube").info("launch tool=%s open_in=%s kind=%s result=%s", safe_tool, safe_destination, kind, outcome)
