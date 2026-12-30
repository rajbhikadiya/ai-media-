"""
Zero-credit public HTTPS Tunnel manager for accessing D:\\AI_Media_Studio
from phones, tablets, and other devices via the Vercel Cloud UI.
Primary: Serveo SSH HTTPS tunnel (built-in Windows OpenSSH, zero account, instant DNS, full CORS + video Range).
Fallback: Cloudflare Quick Tunnel (cloudflared) when reachable.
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

import httpx

from backend.config import BIN_DIR, CACHE_DIR

CLOUDFLARED_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
)
VERCEL_STUDIO_URL = "https://ai-media-studio-green.vercel.app"

_lock = threading.RLock()
_proc: Optional[subprocess.Popen[str]] = None
_log_fh: Optional[Any] = None
_tunnel_url: Optional[str] = None
_tunnel_provider: Optional[str] = None
_last_error: Optional[str] = None


def _ensure_tunnel_ssh_key() -> Path:
    """Create a persistent passphrase-less ed25519 key in D:/AI_Media_Studio/cache/ssh."""
    ssh_dir = CACHE_DIR / "ssh"
    ssh_dir.mkdir(parents=True, exist_ok=True)
    key_path = ssh_dir / "tunnel_ed25519"
    if not key_path.exists():
        ssh_keygen = shutil.which("ssh-keygen") or "ssh-keygen"
        subprocess.run(
            [ssh_keygen, "-q", "-t", "ed25519", "-N", "", "-f", str(key_path)],
            check=True,
            capture_output=True,
            text=True,
        )
    return key_path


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

    with httpx.stream("GET", CLOUDFLARED_URL, follow_redirects=True, timeout=60.0) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_bytes():
                fh.write(chunk)
    tmp.replace(target)
    return target


def stop_tunnel() -> None:
    """Terminate running tunnel subprocess cleanly."""
    global _proc, _log_fh, _tunnel_url, _tunnel_provider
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
        _tunnel_provider = None


atexit.register(stop_tunnel)


def get_tunnel_status() -> Dict[str, Any]:
    """Return current public HTTPS tunnel status and mobile share URL."""
    running = _proc is not None and _proc.poll() is None and bool(_tunnel_url)
    share_url = f"{VERCEL_STUDIO_URL}/?backend={_tunnel_url}" if running and _tunnel_url else None
    return {
        "running": running,
        "provider": _tunnel_provider if running else None,
        "tunnel_url": _tunnel_url if running else None,
        "share_url": share_url,
        "vercel_url": VERCEL_STUDIO_URL,
        "error": None if running else _last_error,
    }


def _verify_live_https(base_url: str, tries: int = 6) -> bool:
    """Verify DNS resolution & live HTTP 200 reachability through the tunnel."""
    for _ in range(tries):
        try:
            r = httpx.get(
                f"{base_url}/api/system/status",
                headers={"Origin": VERCEL_STUDIO_URL},
                timeout=4.0,
            )
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(1.2)
    return False


def _launch_and_wait(
    cmd: list[str],
    url_pattern: str,
    log_path: Path,
    provider_name: str,
    timeout_sec: float,
    require_marker: Optional[str] = None,
) -> Optional[str]:
    global _proc, _log_fh
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("", encoding="utf-8")
    _log_fh = log_path.open("w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=_log_fh,
        stderr=subprocess.STDOUT,
    )
    _proc = proc

    deadline = time.time() + timeout_sec
    url_found: Optional[str] = None
    marker_ok = require_marker is None
    while time.time() < deadline:
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            text = ""
        m = re.search(url_pattern, text)
        if m:
            url_found = m.group(0)
        if require_marker and require_marker in text:
            marker_ok = True
        if url_found and marker_ok:
            if _verify_live_https(url_found):
                return url_found
            break
        if proc.poll() is not None:
            break
        time.sleep(0.5)

    stop_tunnel()
    return None


def start_tunnel(local_port: int = 7860, timeout_sec: float = 20.0) -> Dict[str, Any]:
    """Start a verified public HTTPS tunnel (Serveo SSH primary, Cloudflare fallback)."""
    global _tunnel_url, _tunnel_provider, _last_error
    with _lock:
        if _proc is not None and _proc.poll() is None and _tunnel_url:
            return get_tunnel_status()

        stop_tunnel()
        _last_error = None
        errors: list[str] = []

        # 1. Try Serveo SSH reverse tunnel (instant DNS, works across mobile networks)
        ssh_bin = shutil.which("ssh")
        if ssh_bin:
            try:
                key_path = _ensure_tunnel_ssh_key()
                cmd = [
                    ssh_bin,
                    "-T",
                    "-i",
                    str(key_path),
                    "-o",
                    "StrictHostKeyChecking=no",
                    "-o",
                    "UserKnownHostsFile=NUL",
                    "-o",
                    "ServerAliveInterval=30",
                    "-o",
                    "ConnectTimeout=8",
                    "-R",
                    f"80:127.0.0.1:{local_port}",
                    "serveo.net",
                ]
                url = _launch_and_wait(
                    cmd=cmd,
                    url_pattern=r"https://[a-zA-Z0-9.-]+\.(?:serveo\.net|serveousercontent\.com)",
                    log_path=CACHE_DIR / "tmp" / "serveo_tunnel.log",
                    provider_name="serveo",
                    timeout_sec=min(15.0, timeout_sec),
                )
                if url:
                    _tunnel_url = url
                    _tunnel_provider = "serveo"
                    return get_tunnel_status()
                errors.append("Serveo tunnel unreachable or timed out.")
            except Exception as exc:
                errors.append(f"Serveo failed: {exc}")

        # 2. Fallback: Cloudflare Quick Tunnel
        try:
            cf_bin = get_cloudflared_path()
            cmd = [
                str(cf_bin),
                "tunnel",
                "--edge-ip-version",
                "4",
                "--protocol",
                "http2",
                "--no-autoupdate",
                "--url",
                f"http://127.0.0.1:{local_port}",
            ]
            url = _launch_and_wait(
                cmd=cmd,
                url_pattern=r"https://[a-zA-Z0-9-]+\.trycloudflare\.com",
                log_path=CACHE_DIR / "tmp" / "cloudflared_tunnel.log",
                provider_name="cloudflared",
                timeout_sec=timeout_sec,
                require_marker="Registered tunnel connection",
            )
            if url:
                _tunnel_url = url
                _tunnel_provider = "cloudflared"
                return get_tunnel_status()
            errors.append("Cloudflare Quick Tunnel DNS failed propagation.")
        except Exception as exc:
            errors.append(f"Cloudflare failed: {exc}")

        _last_error = " | ".join(errors) or "No public tunnel provider succeeded."
        return get_tunnel_status()
