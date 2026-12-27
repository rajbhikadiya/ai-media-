"""
One-command launcher for D:/AI_Media_Studio.
Starts FastAPI server on http://127.0.0.1:7860 and opens the browser.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from backend.config import configure_environment

configure_environment()

import uvicorn


def _open_browser() -> None:
    time.sleep(1.3)
    url = "http://127.0.0.1:7860"
    print(f"\n[*] Studio ready at {url}\n")
    try:
        webbrowser.open(url)
    except Exception:
        pass


if __name__ == "__main__":
    print("=" * 68)
    print("  D:\\AI_Media_Studio — Zero-Credit AI Audio, Voice, SFX & Video")
    print("  All models, caches & outputs are stored on Drive D:")
    print("=" * 68)
    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run("backend.app:app", host="127.0.0.1", port=7860, reload=False, log_level="info")
