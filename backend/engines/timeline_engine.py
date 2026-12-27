"""
Post-Production Editable Timeline & Project Archive Engine (Section 4.9 & Phase 9).
Separates the editable timeline specification (`timeline.json`) from the final
rendered MP4 so users can tweak transitions, volumes, trimming, or subtitles and
re-render without regenerating AI shots.
"""

from __future__ import annotations

import json
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import soundfile as sf

from backend.agents.quality_control import inspect_timeline_sync, run_asset_qc
from backend.config import OUTPUTS_DIR, PROJECTS_DIR
from backend.database.repositories import (
    create_asset,
    get_asset,
    get_project,
    get_project_bundle,
    get_timeline,
    list_assets,
    list_shots,
    save_timeline,
    update_project,
)
from backend.engines.audio_engine import mix_audio_tracks
from backend.engines.image_video_engine import (
    animate_image_ken_burns,
    fit_clip_to_duration,
    mux_video_and_audio,
)
from backend.engines.gpu_manager import gpu_slot


def _to_url(path: Path) -> Optional[str]:
    try:
        rel = path.resolve().relative_to(OUTPUTS_DIR.resolve())
        return "/outputs/" + str(rel).replace("\\", "/")
    except Exception:
        pass
    try:
        rel = path.resolve().relative_to(PROJECTS_DIR.resolve())
        return "/projects-files/" + str(rel).replace("\\", "/")
    except Exception:
        return None


def build_timeline_from_project(project_id: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Build or refresh an editable timeline JSON from current shot & audio assets."""
    proj = get_project(project_id, db_path=db_path)
    if not proj:
        raise ValueError(f"Project {project_id} not found.")

    shots = list_shots(project_id, db_path=db_path)
    assets = list_assets(project_id, db_path=db_path)
    music_asset = next((a for a in assets if a["kind"] == "music"), None)
    sfx_asset = next((a for a in assets if a["kind"] in ("sfx", "ambience")), None)

    video_clips: List[Dict[str, Any]] = []
    dialogue_clips: List[Dict[str, Any]] = []
    cursor = 0.0
    t_dur = float(proj.get("transition_dur") if proj.get("transition_dur") is not None else 0.6)
    transition = proj.get("transition") or "dissolve"

    for idx, shot in enumerate(shots):
        dur = float(shot.get("duration_sec") or 5.0)
        voice_asset = get_asset(shot["voice_asset_id"], db_path=db_path) if shot.get("voice_asset_id") else None
        if voice_asset and Path(voice_asset["file_path"]).exists():
            v_dur = float(sf.info(voice_asset["file_path"]).duration)
            dur = max(dur, v_dur + 0.8)
            dialogue_clips.append(
                {
                    "shot_id": shot["id"],
                    "asset_id": voice_asset["id"],
                    "file_path": voice_asset["file_path"],
                    "start_sec": round(cursor + 0.25, 3),
                    "duration_sec": round(v_dur, 3),
                    "volume": 1.0,
                }
            )

        vid_asset = get_asset(shot["video_asset_id"], db_path=db_path) if shot.get("video_asset_id") else None
        sb_asset = get_asset(shot["storyboard_asset_id"], db_path=db_path) if shot.get("storyboard_asset_id") else None
        video_clips.append(
            {
                "order": idx,
                "shot_id": shot["id"],
                "asset_id": vid_asset["id"] if vid_asset else (sb_asset["id"] if sb_asset else None),
                "source_kind": "video" if vid_asset else ("storyboard" if sb_asset else "missing"),
                "file_path": vid_asset["file_path"] if vid_asset else (sb_asset["file_path"] if sb_asset else ""),
                "start_sec": round(cursor, 3),
                "duration_sec": round(dur, 3),
                "motion": shot.get("camera_movement") or "zoom_in",
                "subtitle": shot.get("dialogue_text") or "",
            }
        )
        cursor += dur

    timeline = {
        "project_id": project_id,
        "width": int(proj["width"]),
        "height": int(proj["height"]),
        "fps": 30,
        "transition": transition,
        "transition_dur": t_dur,
        "include_subtitles": True,
        "total_duration_sec": round(cursor, 2),
        "video_track": video_clips,
        "audio_tracks": {
            "dialogue": dialogue_clips,
            "music": {
                "asset_id": music_asset["id"] if music_asset else None,
                "file_path": music_asset["file_path"] if music_asset else "",
                "volume": 0.24,
            },
            "sfx": {
                "asset_id": sfx_asset["id"] if sfx_asset else None,
                "file_path": sfx_asset["file_path"] if sfx_asset else "",
                "volume": 0.32,
            },
        },
    }

    save_timeline(project_id, timeline, db_path=db_path)
    tl_file = PROJECTS_DIR / project_id / "timeline.json"
    tl_file.parent.mkdir(parents=True, exist_ok=True)
    tl_file.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    return timeline


def render_timeline(
    project_id: str,
    timeline_override: Optional[Dict[str, Any]] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Assemble all timeline tracks into a final HD MP4 + QC report."""
    proj = get_project(project_id, db_path=db_path)
    if not proj:
        raise ValueError(f"Project {project_id} not found.")

    timeline = timeline_override or get_timeline(project_id, db_path=db_path) or build_timeline_from_project(project_id, db_path=db_path)
    if timeline_override:
        save_timeline(project_id, timeline, db_path=db_path)

    proj_dir = PROJECTS_DIR / project_id / "renders"
    proj_dir.mkdir(parents=True, exist_ok=True)

    # Free cached Diffusers/Transformers models before spawning FFmpeg on Windows 16 GB hosts
    gpu_slot.unload()

    w = int(timeline.get("width") or proj["width"])
    h = int(timeline.get("height") or proj["height"])
    fps = int(timeline.get("fps") or 30)
    transition = timeline.get("transition") or "dissolve"
    t_dur = float(timeline.get("transition_dur") if timeline.get("transition_dur") is not None else 0.6)
    include_subs = bool(timeline.get("include_subtitles", True))

    v_clips = timeline.get("video_track") or []
    if not v_clips:
        raise ValueError("Timeline has no video clips to render.")

    use_xfade = transition != "cut" and t_dur > 0 and len(v_clips) > 1
    fade_pad = t_dur if use_xfade else 0.0

    prepared_clips: List[Path] = []
    total_dur = 0.0
    for idx, item in enumerate(v_clips):
        src = Path(item["file_path"])
        if not src.exists():
            raise ValueError(f"Missing clip file on timeline: {src}")
        base_dur = float(item.get("duration_sec") or 5.0)
        total_dur += base_dur
        clip_dur = base_dur + (fade_pad if idx < len(v_clips) - 1 else 0.0)
        sub = item.get("subtitle") if include_subs else None
        out_clip = proj_dir / f"tl_clip_{idx:02d}_{uuid.uuid4().hex[:5]}.mp4"

        if item.get("source_kind") == "storyboard" or src.suffix.lower() in (".png", ".jpg", ".webp"):
            animate_image_ken_burns(
                image_path=src,
                duration_sec=clip_dur,
                width=w,
                height=h,
                fps=fps,
                motion=item.get("motion") or "zoom_in",
                subtitle=sub,
                out_path=out_clip,
            )
        else:
            fit_clip_to_duration(
                clip_path=src,
                duration_sec=clip_dur,
                width=w,
                height=h,
                fps=fps,
                subtitle=sub,
                out_path=out_clip,
            )
        prepared_clips.append(out_clip)

    # Build timed dialogue master WAV
    sr = 24000
    dialogue_items = (timeline.get("audio_tracks") or {}).get("dialogue") or []
    voice_master: Optional[Path] = None
    if dialogue_items:
        buf = np.zeros(int(round(max(1.0, total_dur) * sr)), dtype=np.float32)
        for d_item in dialogue_items:
            dp = Path(d_item["file_path"])
            if not dp.exists():
                continue
            wav, file_sr = sf.read(str(dp), dtype="float32")
            if wav.ndim > 1:
                wav = wav.mean(axis=1)
            start_idx = int(round(float(d_item.get("start_sec") or 0.0) * sr))
            end_idx = min(len(buf), start_idx + len(wav))
            if end_idx > start_idx:
                buf[start_idx:end_idx] += wav[: end_idx - start_idx] * float(d_item.get("volume") or 1.0)
        voice_master = proj_dir / f"dialogue_master_{uuid.uuid4().hex[:6]}.wav"
        sf.write(str(voice_master), np.clip(buf, -0.98, 0.98), sr)

    music_cfg = (timeline.get("audio_tracks") or {}).get("music") or {}
    sfx_cfg = (timeline.get("audio_tracks") or {}).get("sfx") or {}
    music_path = Path(music_cfg["file_path"]) if music_cfg.get("file_path") and Path(music_cfg["file_path"]).exists() else None
    sfx_path = Path(sfx_cfg["file_path"]) if sfx_cfg.get("file_path") and Path(sfx_cfg["file_path"]).exists() else None

    mixed_audio: Optional[Path] = None
    if any([voice_master, music_path, sfx_path]):
        mixed_audio = proj_dir / f"audio_mix_{uuid.uuid4().hex[:6]}.wav"
        mix_audio_tracks(
            voice_path=voice_master,
            music_path=music_path,
            sfx_path=sfx_path,
            music_volume=float(music_cfg.get("volume") if music_cfg.get("volume") is not None else 0.24),
            sfx_volume=float(sfx_cfg.get("volume") if sfx_cfg.get("volume") is not None else 0.32),
            target_duration=total_dur,
            out_path=mixed_audio,
        )

    final_mp4 = proj_dir / f"final_{project_id}_{uuid.uuid4().hex[:6]}.mp4"
    res = mux_video_and_audio(
        clip_paths=prepared_clips,
        audio_path=mixed_audio,
        width=w,
        height=h,
        fps=fps,
        transition=transition,
        transition_dur=t_dur,
        out_path=final_mp4,
    )

    qc = run_asset_qc("final_render", final_mp4, expected_w=w, expected_h=h)
    sync = inspect_timeline_sync(final_mp4, mixed_audio)
    qc["sync"] = sync

    final_asset = create_asset(
        {
            "project_id": project_id,
            "kind": "final_render",
            "file_path": str(final_mp4),
            "url": _to_url(final_mp4),
            "model_key": "timeline-renderer",
            "params": {"width": w, "height": h, "fps": fps, "transition": transition},
            "qc_status": qc["status"],
            "qc_report": qc,
            "approved": qc["status"] == "PASS",
        },
        db_path=db_path,
    )
    update_project(project_id, {"status": "rendered", "final_asset_id": final_asset["id"]}, db_path=db_path)

    return {
        **res,
        "asset": final_asset,
        "qc": qc,
        "timeline": timeline,
    }


def export_project_archive(project_id: str, db_path: Optional[Path] = None) -> Path:
    """Create an editable ZIP archive containing project metadata, timeline, QC reports, and media."""
    bundle = get_project_bundle(project_id, db_path=db_path)
    if not bundle:
        raise ValueError(f"Project {project_id} not found.")

    proj_root = PROJECTS_DIR / project_id
    proj_root.mkdir(parents=True, exist_ok=True)
    zip_path = proj_root / f"{project_id}_archive.zip"

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project_bundle.json", json.dumps(bundle, indent=2))
        if bundle.get("timeline"):
            zf.writestr("timeline.json", json.dumps(bundle["timeline"], indent=2))
        added: set[str] = set()
        for asset in bundle.get("assets", []):
            fp = Path(asset["file_path"])
            if fp.exists() and str(fp) not in added:
                added.add(str(fp))
                zf.write(fp, arcname=f"media/{fp.name}")

    return zip_path
