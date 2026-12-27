"""
Quality Control Engine implementing the blueprint's QC Algorithm (Section 5C).
Inspects generated images, videos, and audio files for corruption, black frames,
flicker, blur, silence, clipping, and audio/video duration sync, producing
PASS / REVIEW / FAIL reports persisted in SQLite.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import imageio.v2 as iio
import numpy as np
import soundfile as sf
from PIL import Image

from backend.config import get_ffmpeg_path


def inspect_image(
    path: Path,
    expected_w: Optional[int] = None,
    expected_h: Optional[int] = None,
) -> Dict[str, Any]:
    issues: List[str] = []
    warnings: List[str] = []

    if not path.exists() or path.stat().st_size < 512:
        return {
            "status": "FAIL",
            "media_type": "image",
            "issues": ["Image file is missing or empty."],
            "warnings": [],
            "metrics": {},
        }

    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            arr = np.asarray(rgb, dtype=np.float32)
    except Exception as exc:
        return {
            "status": "FAIL",
            "media_type": "image",
            "issues": [f"Cannot decode image: {exc}"],
            "warnings": [],
            "metrics": {},
        }

    mean_val = float(arr.mean())
    std_val = float(arr.std())
    gray = arr.mean(axis=2)
    gx = np.abs(np.diff(gray, axis=1)).mean()
    gy = np.abs(np.diff(gray, axis=0)).mean()
    sharpness = float(gx + gy)

    if expected_w and expected_h and (w != expected_w or h != expected_h):
        warnings.append(f"Dimensions {w}x{h} differ from requested {expected_w}x{expected_h}.")
    if mean_val < 4.0 or std_val < 3.0:
        issues.append(f"Black or flat empty image detected (mean={mean_val:.2f}, std={std_val:.2f}).")
    elif mean_val > 251.0 and std_val < 4.0:
        issues.append(f"Overexposed blank white image detected (mean={mean_val:.2f}).")
    if sharpness < 3.5:
        warnings.append(f"Low visual edge detail / potential blur (sharpness={sharpness:.2f}).")

    status = "FAIL" if issues else ("REVIEW" if warnings else "PASS")
    return {
        "status": status,
        "media_type": "image",
        "issues": issues,
        "warnings": warnings,
        "metrics": {
            "width": w,
            "height": h,
            "mean": round(mean_val, 2),
            "std": round(std_val, 2),
            "sharpness": round(sharpness, 2),
        },
    }


def _probe_video(path: Path) -> Dict[str, Any]:
    ffmpeg = get_ffmpeg_path()
    proc = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True, check=False)
    stderr = proc.stderr
    dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    dur = (
        int(dur_m.group(1)) * 3600 + int(dur_m.group(2)) * 60 + float(dur_m.group(3))
        if dur_m
        else 0.0
    )
    dim_m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", stderr)
    w, h = (int(dim_m.group(1)), int(dim_m.group(2))) if dim_m else (0, 0)
    fps_m = re.search(r"(\d+(?:\.\d+)?)\s*fps", stderr)
    fps = float(fps_m.group(1)) if fps_m else 0.0
    has_audio = "Audio:" in stderr
    return {"duration_sec": round(dur, 2), "width": w, "height": h, "fps": fps, "has_audio": has_audio}


def inspect_video(
    path: Path,
    expected_w: Optional[int] = None,
    expected_h: Optional[int] = None,
    min_duration_sec: float = 0.8,
) -> Dict[str, Any]:
    issues: List[str] = []
    warnings: List[str] = []

    if not path.exists() or path.stat().st_size < 2048:
        return {
            "status": "FAIL",
            "media_type": "video",
            "issues": ["Video file missing or too small."],
            "warnings": [],
            "metrics": {},
        }

    meta = _probe_video(path)
    if meta["width"] == 0 or meta["duration_sec"] <= 0:
        return {
            "status": "FAIL",
            "media_type": "video",
            "issues": ["Invalid video stream or zero duration."],
            "warnings": [],
            "metrics": meta,
        }

    if expected_w and expected_h and (meta["width"] != expected_w or meta["height"] != expected_h):
        warnings.append(
            f"Video resolution {meta['width']}x{meta['height']} != target {expected_w}x{expected_h}."
        )
    if meta["duration_sec"] < min_duration_sec:
        issues.append(f"Video duration {meta['duration_sec']}s below minimum {min_duration_sec}s.")

    # Sample frames to detect black frames & heavy flicker
    black_frames = 0
    means: List[float] = []
    sharp_vals: List[float] = []
    try:
        reader = iio.get_reader(str(path), "ffmpeg")
        try:
            total_est = max(1, int(meta["duration_sec"] * max(1.0, meta["fps"])))
            indices = sorted({0, total_est // 4, total_est // 2, (3 * total_est) // 4, max(0, total_est - 2)})
            for idx in indices:
                try:
                    fr = reader.get_data(idx).astype(np.float32)
                except Exception:
                    continue
                m = float(fr.mean())
                s = float(fr.std())
                means.append(m)
                gray = fr.mean(axis=2)
                sharp_vals.append(float(np.abs(np.diff(gray, axis=1)).mean() + np.abs(np.diff(gray, axis=0)).mean()))
                if m < 4.0 or s < 3.0:
                    black_frames += 1
        finally:
            reader.close()
    except Exception as exc:
        warnings.append(f"Frame sampling warning: {exc}")

    flicker_delta = float(np.max(np.abs(np.diff(means)))) if len(means) >= 2 else 0.0
    avg_sharp = float(np.mean(sharp_vals)) if sharp_vals else 0.0

    if black_frames > 0 and black_frames == len(means):
        issues.append("All sampled frames are black or blank.")
    elif black_frames > 0:
        warnings.append(f"Detected {black_frames} dark/blank frame(s).")
    if flicker_delta > 45.0:
        warnings.append(f"Strong luminance jump across sampled frames (delta={flicker_delta:.1f}).")
    if sharp_vals and avg_sharp < 3.0:
        warnings.append(f"Video frames appear soft/blurry (sharpness={avg_sharp:.2f}).")

    status = "FAIL" if issues else ("REVIEW" if warnings else "PASS")
    return {
        "status": status,
        "media_type": "video",
        "issues": issues,
        "warnings": warnings,
        "metrics": {
            **meta,
            "sampled_frames": len(means),
            "black_frames": black_frames,
            "flicker_delta": round(flicker_delta, 2),
            "avg_sharpness": round(avg_sharp, 2),
        },
    }


def inspect_audio(path: Path, min_duration_sec: float = 0.25) -> Dict[str, Any]:
    issues: List[str] = []
    warnings: List[str] = []

    if not path.exists() or path.stat().st_size < 512:
        return {
            "status": "FAIL",
            "media_type": "audio",
            "issues": ["Audio file missing or empty."],
            "warnings": [],
            "metrics": {},
        }

    try:
        data, sr = sf.read(str(path), dtype="float32")
    except Exception as exc:
        return {
            "status": "FAIL",
            "media_type": "audio",
            "issues": [f"Cannot decode audio: {exc}"],
            "warnings": [],
            "metrics": {},
        }

    if data.ndim > 1:
        data = data.mean(axis=1)
    dur = len(data) / float(sr) if sr else 0.0
    if dur < min_duration_sec:
        issues.append(f"Audio duration {dur:.2f}s below minimum {min_duration_sec}s.")
    if np.isnan(data).any():
        issues.append("Audio contains NaN samples.")

    rms = float(np.sqrt(np.mean(data ** 2))) if data.size else 0.0
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    clip_ratio = float(np.mean(np.abs(data) >= 0.995)) if data.size else 0.0

    if rms < 1e-4:
        issues.append(f"Audio is silent (rms={rms:.6f}).")
    if clip_ratio > 0.05:
        issues.append(f"Severe audio clipping detected ({clip_ratio * 100:.1f}% samples >= 0.995).")
    elif clip_ratio > 0.01:
        warnings.append(f"Minor clipping detected ({clip_ratio * 100:.2f}% samples).")

    status = "FAIL" if issues else ("REVIEW" if warnings else "PASS")
    return {
        "status": status,
        "media_type": "audio",
        "issues": issues,
        "warnings": warnings,
        "metrics": {
            "sample_rate": int(sr),
            "duration_sec": round(dur, 2),
            "rms": round(rms, 5),
            "peak": round(peak, 4),
            "clip_ratio": round(clip_ratio, 5),
        },
    }


def inspect_timeline_sync(video_path: Path, audio_path: Optional[Path]) -> Dict[str, Any]:
    v_meta = _probe_video(video_path)
    if not audio_path or not audio_path.exists():
        return {"in_sync": True, "video_duration": v_meta["duration_sec"], "audio_duration": 0.0, "delta_sec": 0.0}
    info = sf.info(str(audio_path))
    a_dur = float(info.duration)
    delta = abs(v_meta["duration_sec"] - a_dur)
    return {
        "in_sync": delta <= 2.2,
        "video_duration": v_meta["duration_sec"],
        "audio_duration": round(a_dur, 2),
        "delta_sec": round(delta, 2),
    }


def run_asset_qc(
    kind: str,
    file_path: Path,
    expected_w: Optional[int] = None,
    expected_h: Optional[int] = None,
) -> Dict[str, Any]:
    if kind in ("image", "storyboard", "character_ref", "env_ref"):
        return inspect_image(file_path, expected_w=expected_w, expected_h=expected_h)
    if kind in ("video", "final_render"):
        return inspect_video(file_path, expected_w=expected_w, expected_h=expected_h)
    if kind in ("voice", "music", "sfx", "ambience", "mix"):
        return inspect_audio(file_path)
    return {"status": "PASS", "media_type": kind, "issues": [], "warnings": [], "metrics": {}}
