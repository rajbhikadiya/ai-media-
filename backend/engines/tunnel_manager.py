"""
Zero-credit Cloudflare Quick Tunnel manager for accessing D:\\AI_Media_Studio
from phones, tablets, and other devices via the Vercel Cloud UI.
"""

from __future__ import annotations

import atexit
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from backend.config import BIN_DIR, CACHE_DIR

CLOUDFLARED_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
)
VERCEL_STUDIO_URL = "https://ai-media-studio-green.vercel.app"

_lock = threading.RLock()
_proc: Optional[subprocess.Popen[str]] = None
_log_fh: Optional[Any] = None
_tunnel_url: Optional[str] = None
_last_error: Optional[str] = None


def get_cloudflared_path() -> Path:
    """Return local bin/cloudflared.exe or download it to Drive D: if missing."""
    target = BIN_DIR / "cloudflared.exe"
    if target.exists() and target.stat().st_size > 1_000_000:
        return target

    sys_cf = shutil.which("cloudflared")
    if sys_cf:
        return Path(sys_cf)

    BIN_DIR.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".download")
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if curl:
        proc = subprocess.run(
            [curl, "-f", "-L", "--retry", "4", "--connect-timeout", "15", "-o", str(tmp), CLOUDFLARED_URL],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1_000_000:
            tmp.replace(target)
            return target

    import httpx

    with httpx.stream("GET", CLOUDFLARED_URL, follow_redirects=True, timeout=60.0) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_bytes():
                fh.write(chunk)
    tmp.replace(target)
    return target


def stop_tunnel() -> None:
    """Terminate running Quick Tunnel subprocess cleanly."""
    global _proc, _log_fh, _tunnel_url
    with _lock:
        if _proc is not None:
            try:
                _proc.terminate()
                _proc.wait(timeout=3)
            except Exception:
                try:
                    _proc.kill()
                except Exception:
                    pass
            _proc = None
        if _log_fh is not None:
            try:
                _log_fh.close()
            except Exception:
                pass
            _log_fh = None
        _tunnel_url = None


atexit.register(stop_tunnel)


def get_tunnel_status() -> Dict[str, Any]:
    """Return current Quick Tunnel connectivity and mobile share URL."""
    running = _proc is not None and _proc.poll() is None and bool(_tunnel_url)
    share_url = f"{VERCEL_STUDIO_URL}/?backend={_tunnel_url}" if running and _tunnel_url else None
    return {
        "running": running,
        "tunnel_url": _tunnel_url if running else None,
        "share_url": share_url,
        "vercel_url": VERCEL_STUDIO_URL,
        "error": None if running else _last_error,
    }


def start_tunnel(local_port: int = 7860, timeout_sec: float = 25.0) -> Dict[str, Any]:
    """Launch cloudflared Quick Tunnel against local_port and wait for public HTTPS URL."""
    global _proc, _log_fh, _tunnel_url, _last_error
    with _lock:
        if _proc is not None and _proc.poll() is None and _tunnel_url:
            return get_tunnel_status()

        stop_tunnel()
        _last_error = None
        log_path = CACHE_DIR / "tmp" / "cloudflared_tunnel.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            log_path.write_text("", encoding="utf-8")
            cf_bin = get_cloudflared_path()
            _log_fh = log_path.open("w", encoding="utf-8", errors="replace")
            proc = subprocess.Popen(
                [
                    str(cf_bin),
                    "tunnel",
                    "--edge-ip-version",
                    "4",
                    "--protocol",
                    "http2",
                    "--no-autoupdate",
                    "--url",
                    f"http://127.0.0.1:{local_port}",
                ],
                stdout=_log_fh,
                stderr=subprocess.STDOUT,
            )
            _proc = proc
        except Exception as exc:
            _last_error = str(exc)
            return get_tunnel_status()

    deadline = time.time() + timeout_sec
    url_found: Optional[str] = None
    registered = False
    while time.time() < deadline:
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            text = ""
        m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", text)
        if m:
            url_found = m.group(0)
        if "Registered tunnel connection" in text:
            registered = True
        if url_found and registered:
            _tunnel_url = url_found
            break
        if proc.poll() is not None:
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            _last_error = " | ".join(lines[-4:]) or "Tunnel exited before URL was assigned."
            break
        time.sleep(0.5)

    if url_found and not _tunnel_url:
        _tunnel_url = url_found
    if not _tunnel_url and not _last_error:
        _last_error = "Timed out waiting for Cloudflare Quick Tunnel URL."
    return get_tunnel_status()
