"""
One-command launcher for D:/AI_Media_Studio.
Starts FastAPI server on http://127.0.0.1:7860 and opens the browser.
Pass `--share` (or run share_studio.bat) to also publish a free HTTPS
Cloudflare Quick Tunnel URL for phones and other devices.
"""

from __future__ import annotations

import argparse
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
from backend.engines.tunnel_manager import start_tunnel, stop_tunnel


def _open_browser() -> None:
    time.sleep(1.3)
    url = "http://127.0.0.1:7860"
    print(f"\n[*] Local Studio ready at {url}\n")
    try:
        webbrowser.open(url)
    except Exception:
        pass


def _start_share_tunnel() -> None:
    time.sleep(1.8)
    print("[*] Starting free HTTPS tunnel for phones & other devices (no account required)...")
    info = start_tunnel(7860)
    if info.get("running") and info.get("share_url"):
        print("=" * 72)
        print(f"  PUBLIC BACKEND URL : {info['tunnel_url']}")
        print(f"  PHONE / OTHER PC   : {info['share_url']}")
        print("  Open the PHONE / OTHER PC link directly on your mobile browser!")
        print("=" * 72)
    else:
        print(f"[!] Could not start tunnel: {info.get('error')}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Launch AI Media Studio")
    parser.add_argument("--share", action="store_true", help="Expose a free HTTPS Cloudflare Quick Tunnel for other devices")
    args = parser.parse_args()

    print("=" * 68)
    print("  D:\\AI_Media_Studio — Zero-Credit AI Audio, Voice, SFX & Video")
    print("  All models, caches & outputs are stored on Drive D:")
    print("=" * 68)
    threading.Thread(target=_open_browser, daemon=True).start()
    if args.share:
        threading.Thread(target=_start_share_tunnel, daemon=True).start()
    try:
        uvicorn.run("backend.app:app", host="127.0.0.1", port=7860, reload=False, log_level="info")
    finally:
        stop_tunnel()
