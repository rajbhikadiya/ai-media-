"""
Client bridge to connect the local D:/AI_Media_Studio UI to a free online
Google Colab / Kaggle GPU worker notebook (running Wan2.1, LTX-Video, LTX-I2V, MusicGen, etc.).
Zero paid APIs, zero credits.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

from backend.config import AUDIO_OUT_DIR, IMAGE_OUT_DIR, STATE_FILE, VIDEO_OUT_DIR


def load_settings() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"colab_url": ""}


def save_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    data = load_settings()
    data.update(updates)
    STATE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def get_colab_url() -> str:
    return (load_settings().get("colab_url") or "").strip().rstrip("/")


def check_colab_health(url: Optional[str] = None) -> Dict[str, Any]:
    target = (url or get_colab_url()).strip().rstrip("/")
    if not target:
        return {"connected": False, "error": "No Colab GPU worker URL configured."}
    try:
        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            resp = client.get(f"{target}/health")
            resp.raise_for_status()
            payload = resp.json()
            return {"connected": True, "url": target, **payload}
    except Exception as exc:
        return {"connected": False, "url": target, "error": str(exc)}


def colab_generate_video(
    prompt: str,
    model_id: str = "wan21",
    num_frames: int = 49,
    steps: int = 24,
    width: int = 832,
    height: int = 480,
    upscale_hd: bool = True,
    url: Optional[str] = None,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    target = (url or get_colab_url()).strip().rstrip("/")
    if not target:
        raise ValueError("Colab GPU URL is not configured. Connect your free Colab worker first.")

    if out_path is None:
        out_path = VIDEO_OUT_DIR / f"colab_vid_{uuid.uuid4().hex[:10]}.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "prompt": prompt,
        "model": model_id,
        "num_frames": num_frames,
        "steps": steps,
        "width": width,
        "height": height,
        "upscale_hd": upscale_hd,
    }
    with httpx.Client(timeout=600.0, follow_redirects=True) as client:
        resp = client.post(f"{target}/generate_video", json=payload)
        resp.raise_for_status()
        out_path.write_bytes(resp.content)

    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "width": 1280 if upscale_hd else width,
        "height": 720 if upscale_hd else height,
        "model": f"colab:{model_id}",
    }


def colab_generate_i2v(
    image_path: Path,
    prompt: str,
    num_frames: int = 49,
    steps: int = 24,
    upscale_hd: bool = True,
    url: Optional[str] = None,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Animate an existing keyframe or previous scene's end frame seamlessly on Colab GPU."""
    target = (url or get_colab_url()).strip().rstrip("/")
    if not target:
        raise ValueError("Colab GPU URL is not configured.")
    if out_path is None:
        out_path = VIDEO_OUT_DIR / f"colab_i2v_{uuid.uuid4().hex[:10]}.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=600.0, follow_redirects=True) as client:
        with open(image_path, "rb") as f:
            resp = client.post(
                f"{target}/generate_i2v",
                data={
                    "prompt": prompt,
                    "num_frames": str(num_frames),
                    "steps": str(steps),
                    "upscale_hd": str(upscale_hd).lower(),
                },
                files={"image": (image_path.name, f, "image/png")},
            )
        resp.raise_for_status()
        out_path.write_bytes(resp.content)

    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "width": 1280 if upscale_hd else 704,
        "height": 720 if upscale_hd else 480,
        "model": "colab:ltx_i2v",
    }


def colab_generate_image(
    prompt: str,
    width: int = 1024,
    height: int = 576,
    steps: int = 4,
    url: Optional[str] = None,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    target = (url or get_colab_url()).strip().rstrip("/")
    if not target:
        raise ValueError("Colab GPU URL is not configured.")
    if out_path is None:
        out_path = IMAGE_OUT_DIR / f"colab_img_{uuid.uuid4().hex[:10]}.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=180.0, follow_redirects=True) as client:
        resp = client.post(
            f"{target}/generate_image",
            json={"prompt": prompt, "width": width, "height": height, "steps": steps},
        )
        resp.raise_for_status()
        out_path.write_bytes(resp.content)

    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "width": width,
        "height": height,
        "model": "colab:sdxl-turbo",
    }


def colab_generate_audio(
    endpoint: str,
    prompt: str,
    duration_sec: float = 10.0,
    url: Optional[str] = None,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    target = (url or get_colab_url()).strip().rstrip("/")
    if not target:
        raise ValueError("Colab GPU URL is not configured.")
    if out_path is None:
        out_path = AUDIO_OUT_DIR / f"colab_{endpoint}_{uuid.uuid4().hex[:10]}.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=240.0, follow_redirects=True) as client:
        resp = client.post(
            f"{target}/{endpoint}",
            json={"prompt": prompt, "duration_sec": duration_sec},
        )
        resp.raise_for_status()
        out_path.write_bytes(resp.content)

    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "duration_sec": duration_sec,
        "model": f"colab:{endpoint}",
    }
