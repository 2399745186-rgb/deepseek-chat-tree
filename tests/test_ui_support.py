"""Shared browser discovery for the Playwright UI tests.

The tests use an installed Chrome/Chromium when one is found. Otherwise they
leave ``executable_path=None`` so Playwright can use its bundled Chromium
(``python -m playwright install chromium``). Set ``CHAT_TREE_CHROME`` to an
explicit browser executable to override discovery.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def find_chrome() -> str | None:
    override = os.environ.get("CHAT_TREE_CHROME", "").strip()
    if override:
        return override

    candidates: list[str] = []
    if sys.platform == "win32":
        for env_name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env_name)
            if base:
                candidates.append(str(Path(base) / "Google/Chrome/Application/chrome.exe"))
                candidates.append(str(Path(base) / "Microsoft/Edge/Application/msedge.exe"))
    elif sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            ]
        )
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate

    # Windows: also respect Chrome/Edge installations that are only on PATH.
    for name in ("chrome", "chrome.exe", "msedge", "msedge.exe", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


CHROME = find_chrome()
