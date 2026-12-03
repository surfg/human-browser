"""Per-user application data and discovery of an installed Chrome."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def state_dir() -> Path:
    if os.environ.get("HUMAN_BROWSER_HOME"):
        return Path(os.environ["HUMAN_BROWSER_HOME"]).expanduser().resolve()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "human-browser-community"


def private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        path.chmod(0o700)
    return path


def chrome_binary(configured: str | None = None) -> str:
    explicit = configured or os.environ.get("HUMAN_BROWSER_CHROME")
    if explicit:
        path = Path(explicit).expanduser()
        found = str(path) if path.is_file() else shutil.which(explicit)
        if found:
            return found
        raise ValueError("Chrome executable not found. Check HUMAN_BROWSER_CHROME or chrome.binary.")
    candidates = []
    if sys.platform == "darwin":
        candidates = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                      Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    elif sys.platform == "win32":
        candidates = [Path(os.environ.get(key, "C:/")) / "Google/Chrome/Application/chrome.exe"
                      for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for path in candidates:
        if path.is_file():
            return str(path)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("Install Google Chrome, or set HUMAN_BROWSER_CHROME to its executable.")
