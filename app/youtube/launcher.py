"""Narrow launcher for canonical, locally constructed YouTube URLs."""
import os
import re
import subprocess
from app.tools import OpenApplicationTool
from app.youtube_identity import VIDEO_ID
from app.youtube.service import CHANNEL, PLAYLIST

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def channel_url(identifier):
    if not CHANNEL.fullmatch(identifier):
        raise ValueError("Invalid channel ID")
    return "https://www.youtube.com/channel/" + identifier


def video_url(identifier, playlist=None):
    if not VIDEO_ID.fullmatch(identifier) or (playlist is not None and not PLAYLIST.fullmatch(playlist)):
        raise ValueError("Invalid video or playlist ID")
    return "https://www.youtube.com/watch?v=" + identifier + ("&list=" + playlist if playlist else "")


def launch(url, destination):
    if not re.fullmatch(r"https://www\.youtube\.com/(?:channel/UC[A-Za-z0-9_-]{22}|watch\?v=[A-Za-z0-9_-]{11}(?:&list=[A-Za-z0-9][A-Za-z0-9_-]{1,127})?)", url):
        raise ValueError("Invalid YouTube URL")
    if destination == "app":
        if not os.path.isfile(CHROME):
            raise OSError("Chrome was not found for the YouTube app window.")
        argv = [CHROME, "--app=" + url]
    elif destination == "brave":
        executable = OpenApplicationTool._find_executable("brave")
        if not executable:
            raise OSError("Brave was not found.")
        argv = [executable, url]
    else:
        raise ValueError("Invalid destination")
    subprocess.Popen(argv, shell=False)
