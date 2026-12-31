"""
FastAPI Backend for D:/AI_Media_Studio
Zero-credit local AI Voice, Music, SFX, Image & Video Generation Studio
with Free Google Colab T4 GPU bridge.
"""

from __future__ import annotations

from backend.config import configure_environment

configure_environment()

import mimetypes
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.config import (
    AUDIO_OUT_DIR,
    BASE_DIR,
    CACHE_DIR,
    COLAB_DIR,
    FRONTEND_DIR,
    IMAGE_OUT_DIR,
    MODEL_CATALOG,
    MODELS_DIR,
    OUTPUTS_DIR,
    PROJECT_OUT_DIR,
    PROJECTS_DIR,
    VIDEO_OUT_DIR,
    get_ffmpeg_path,
)
from backend.api.project_routes import bind_job_submitter, router as project_router
from backend.core.model_registry import MODEL_REGISTRY, is_model_installed
from backend.database.db import init_db
from backend.engines.audio_engine import (
    DSP_SFX_PRESETS,
    generate_ai_music,
    generate_ai_sfx,
    generate_dsp_sfx,
    mix_audio_tracks,
)
from backend.engines.colab_client import (
    check_colab_health,
    colab_generate_audio,
    colab_generate_image,
    colab_generate_video,
    get_colab_url,
    save_settings,
)
from backend.engines.gpu_manager import gpu_slot, retry_load
from backend.engines.animator_2d import animate_2d_layered_shot
from backend.engines.image_video_engine import (
    animate_image_ken_burns,
    generate_ai_image,
    generate_local_animatediff_video,
    mux_video_and_audio,
)
from backend.engines.prompt_enhancer import STYLE_PROFILES, enhance_prompt, is_animation_style
from backend.engines.story_pipeline import run_full_production
from backend.engines.tunnel_manager import get_tunnel_status, start_tunnel, stop_tunnel
from backend.engines.tts_engine import (
    EDGE_VOICE_PRESETS,
    KOKORO_VOICE_PRESETS,
    ensure_kokoro_assets,
    synthesize_dialogue,
    synthesize_speech,
)

app = FastAPI(
    title="D:\\AI_Media_Studio",
    description="Zero-credit Local & Hybrid Colab AI Audio, Voice, SFX, Image & Video Studio",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,
)

# Initialize SQLite persistence & mount static directories with explicit MIME types
init_db()
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/javascript", ".js")
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")
app.mount("/projects-files", StaticFiles(directory=str(PROJECTS_DIR)), name="projects_files")
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ---------------------------------------------------------------------------
# Background Job Queue
# ---------------------------------------------------------------------------

_executor = ThreadPoolExecutor(max_workers=2)
_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def _to_output_url(file_path: Optional[str]) -> Optional[str]:
    if not file_path:
        return None
    try:
        rel = Path(file_path).resolve().relative_to(OUTPUTS_DIR.resolve())
        return "/outputs/" + str(rel).replace("\\", "/")
    except Exception:
        pass
    try:
        rel = Path(file_path).resolve().relative_to(PROJECTS_DIR.resolve())
        return "/projects-files/" + str(rel).replace("\\", "/")
    except Exception:
        return None


def _submit_job(kind: str, fn: Callable[[Callable[[str, int], None]], Dict[str, Any]]) -> str:
    job_id = uuid.uuid4().hex[:12]
    with _jobs_lock:
        _jobs[job_id] = {
            "job_id": job_id,
            "kind": kind,
            "status": "queued",
            "progress": 0,
            "message": "Queued...",
            "created_at": time.time(),
            "result": None,
            "error": None,
        }

    def _progress(msg: str, pct: int) -> None:
        with _jobs_lock:
            if job_id in _jobs:
                _jobs[job_id]["message"] = msg
                _jobs[job_id]["progress"] = max(0, min(100, int(pct)))

    def _runner() -> None:
        with _jobs_lock:
            _jobs[job_id]["status"] = "running"
            _jobs[job_id]["progress"] = 5
            _jobs[job_id]["message"] = "Starting..."
        try:
            res = fn(_progress)
            if isinstance(res, dict) and "file_path" in res and "url" not in res:
                res["url"] = _to_output_url(res["file_path"])
            with _jobs_lock:
                _jobs[job_id]["status"] = "completed"
                _jobs[job_id]["progress"] = 100
                _jobs[job_id]["message"] = "Completed"
                _jobs[job_id]["result"] = res
        except Exception as exc:
            with _jobs_lock:
                _jobs[job_id]["status"] = "failed"
                _jobs[job_id]["message"] = f"Error: {exc}"
                _jobs[job_id]["error"] = str(exc)

    _executor.submit(_runner)
    return job_id


bind_job_submitter(_submit_job)
app.include_router(project_router)


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class TTSRequest(BaseModel):
    text: str
    engine: str = "auto"
    voice: Optional[str] = None
    speed: float = 1.0
    pitch_hz: int = 0


class DialogueLine(BaseModel):
    speaker: str = "Narrator"
    text: str
    voice: Optional[str] = None


class DialogueRequest(BaseModel):
    lines: List[DialogueLine]
    engine: str = "auto"
    gap_sec: float = 0.45


class MusicRequest(BaseModel):
    prompt: str
    duration_sec: float = 10.0
    guidance_scale: float = 3.0
    backend: str = "local"  # local | colab


class SFXRequest(BaseModel):
    mode: str = "ai"  # ai | dsp | colab
    prompt: str = ""
    preset: str = "rain"
    duration_sec: float = 5.0
    steps: int = 20


class MixRequest(BaseModel):
    voice_rel: Optional[str] = None
    music_rel: Optional[str] = None
    sfx_rel: Optional[str] = None
    music_volume: float = 0.25
    sfx_volume: float = 0.35
    target_duration: Optional[float] = None


class ImageRequest(BaseModel):
    prompt: str
    negative_prompt: str = "blurry, deformed, ugly, watermark, text, low quality"
    model_choice: str = "realistic"  # realistic | sd-turbo | dreamshaper | colab
    style: str = "cinema"
    width: int = 768
    height: int = 432
    steps: Optional[int] = None
    seed: Optional[int] = None


class VideoRequest(BaseModel):
    prompt: str
    negative_prompt: str = "bad quality, blurry, distorted, flicker, watermark"
    backend: str = "local_animatediff_lightning"  # local_animatediff_lightning | local_cinema | local_storyboard | local_animatediff | colab_wan21 | colab_ltx
    style: str = "cinema"
    duration_sec: float = 5.0
    width: int = 1280
    height: int = 720
    steps: Optional[int] = None
    num_frames: int = 16
    motion: str = "zoom_in"
    subtitle: Optional[str] = None
    seed: Optional[int] = None


class SceneItem(BaseModel):
    narration: str = ""
    visual_prompt: str = ""
    duration_sec: Optional[float] = None


class FullFilmRequest(BaseModel):
    prompt: str
    scenes: Optional[List[SceneItem]] = None
    style: str = "cinema"
    tts_engine: str = "auto"
    voice: Optional[str] = None
    music_prompt: str = "cinematic atmospheric instrumental background score"
    sfx_mode: str = "dsp"  # dsp | ai | none
    sfx_prompt_or_preset: str = "wind"
    video_backend: str = "local_cinema"  # local_cinema | local_animatediff_lightning | local_storyboard | local_animatediff | colab_gpu | colab_i2v_chain | auto
    transition: str = "dissolve"  # dissolve | fadeblack | smoothleft | wipeleft | cut
    transition_dur: float = 0.6
    width: int = 1280
    height: int = 720
    include_subtitles: bool = True


class ColabConnectRequest(BaseModel):
    url: str = Field(..., description="Public Colab worker URL e.g. https://xxxx.trycloudflare.com")


class ModelDownloadRequest(BaseModel):
    model_key: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _disk_stats(path_str: str) -> Dict[str, float]:
    try:
        usage = shutil.disk_usage(path_str)
        return {
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "free_gb": round(usage.free / (1024 ** 3), 2),
            "used_gb": round(usage.used / (1024 ** 3), 2),
        }
    except Exception:
        return {"total_gb": 0.0, "free_gb": 0.0, "used_gb": 0.0}


def _is_model_cached(repo_id: str, key: str) -> bool:
    if key in MODEL_REGISTRY:
        return is_model_installed(key)
    hub_dir = CACHE_DIR / "hf" / "hub"
    folder_name = "models--" + repo_id.replace("/", "--")
    target = hub_dir / folder_name / "snapshots"
    if not target.exists():
        return False
    return any(target.iterdir())


def _resolve_output_rel(rel_or_url: Optional[str]) -> Optional[Path]:
    if not rel_or_url:
        return None
    cleaned = rel_or_url.strip()
    if cleaned.startswith("/outputs/"):
        cleaned = cleaned[len("/outputs/") :]
    cleaned = cleaned.lstrip("/\\")
    p = (OUTPUTS_DIR / cleaned).resolve()
    if OUTPUTS_DIR.resolve() not in p.parents and p != OUTPUTS_DIR.resolve():
        raise ValueError("Invalid output file path.")
    if not p.exists():
        raise ValueError(f"Output file not found: {cleaned}")
    return p


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
def serve_home():
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"status": "ok", "message": "AI Media Studio backend running."}


@app.get("/api/system/status")
def system_status():
    return {
        "base_dir": str(BASE_DIR),
        "cache_dir": str(CACHE_DIR),
        "ffmpeg": get_ffmpeg_path(),
        "gpu": gpu_slot.get_device_info(),
        "disks": {
            "D": _disk_stats("D:\\"),
            "C": _disk_stats("C:\\"),
        },
        "colab_url": get_colab_url(),
        "presets": {
            "edge_voices": EDGE_VOICE_PRESETS,
            "kokoro_voices": KOKORO_VOICE_PRESETS,
            "dsp_sfx": DSP_SFX_PRESETS,
            "styles": [{"id": k, "label": v["label"]} for k, v in STYLE_PROFILES.items()],
        },
    }


@app.get("/api/models/catalog")
def models_catalog():
    items = []
    for key, info in MODEL_CATALOG.items():
        items.append(
            {
                "key": key,
                **info,
                "cached": _is_model_cached(info["repo_id"], key) if info["target"] == "local" else False,
            }
        )
    return {"models": items}


@app.post("/api/models/download")
def download_model(req: ModelDownloadRequest):
    if req.model_key not in MODEL_CATALOG:
        raise HTTPException(status_code=404, detail="Unknown model key")
    info = MODEL_CATALOG[req.model_key]
    if info["target"] != "local":
        raise HTTPException(status_code=400, detail="Colab models run on Colab, not locally.")

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress(f"Downloading {info['name']} to D:/AI_Media_Studio...", 15)
        if req.model_key == "kokoro-onnx":
            m_path, v_path = retry_load(ensure_kokoro_assets)
            return {"model_key": req.model_key, "paths": [str(m_path), str(v_path)]}
        from huggingface_hub import snapshot_download

        allow = None
        ignore = ["*.ckpt", "*.msgpack", "*.h5", "safety_checker/*", "safety_checker/**"]
        if req.model_key in ("sd-turbo", "mistoon-anime"):
            allow = ["*.json", "*.txt", "*fp16*"]
        if req.model_key == "animatediff-lightning":
            allow = ["animatediff_lightning_8step_diffusers.safetensors"]
        if req.model_key in ("musicgen-small", "audioldm-sfx", "mms-tts-hin", "realistic-vision-v51"):
            ignore.append("*.bin")
        local_dir = retry_load(
            lambda: snapshot_download(
                repo_id=info["repo_id"],
                allow_patterns=allow,
                ignore_patterns=ignore,
                max_workers=1,
            )
        )
        return {"model_key": req.model_key, "repo_id": info["repo_id"], "snapshot": local_dir}

    job_id = _submit_job(f"download:{req.model_key}", _task)
    return {"job_id": job_id}


@app.post("/api/gpu/unload")
def unload_gpu():
    gpu_slot.unload()
    return {"status": "unloaded", "gpu": gpu_slot.get_device_info()}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return dict(job)


@app.get("/api/jobs")
def list_jobs():
    with _jobs_lock:
        items = sorted(_jobs.values(), key=lambda x: x["created_at"], reverse=True)[:30]
        return {"jobs": items}


@app.post("/api/colab/connect")
def connect_colab(req: ColabConnectRequest):
    clean_url = req.url.strip().rstrip("/")
    save_settings({"colab_url": clean_url})
    health = check_colab_health(clean_url)
    return health


@app.get("/api/colab/status")
def colab_status():
    return check_colab_health()


@app.get("/api/colab/notebook")
def download_colab_notebook():
    nb = COLAB_DIR / "AI_Media_Studio_Colab_GPU.ipynb"
    if not nb.exists():
        raise HTTPException(status_code=404, detail="Colab notebook not found.")
    return FileResponse(
        str(nb),
        media_type="application/x-ipynb+json",
        filename="AI_Media_Studio_Colab_GPU.ipynb",
    )


# ---------------------------------------------------------------------------
# Generation Endpoints (Async Jobs)
# ---------------------------------------------------------------------------

@app.post("/api/generate/tts")
def api_generate_tts(req: TTSRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress(f"Synthesizing speech ({req.engine})...", 35)
        return synthesize_speech(
            text=req.text,
            engine=req.engine,
            voice=req.voice,
            speed=req.speed,
            pitch_hz=req.pitch_hz,
        )

    return {"job_id": _submit_job("tts", _task)}


@app.post("/api/generate/dialogue")
def api_generate_dialogue(req: DialogueRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress(f"Synthesizing {len(req.lines)} dialogue lines...", 25)
        lines = [ln.model_dump() for ln in req.lines]
        return synthesize_dialogue(lines=lines, engine=req.engine, gap_sec=req.gap_sec)

    return {"job_id": _submit_job("dialogue", _task)}


@app.post("/api/generate/music")
def api_generate_music(req: MusicRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        if req.backend == "colab":
            progress("Generating AI Music on Free Colab T4 GPU...", 30)
            return colab_generate_audio("generate_music", req.prompt, req.duration_sec)
        progress("Generating AI Music locally (MusicGen-Small)...", 25)
        return generate_ai_music(
            prompt=req.prompt,
            duration_sec=req.duration_sec,
            guidance_scale=req.guidance_scale,
        )

    return {"job_id": _submit_job("music", _task)}


@app.post("/api/generate/sfx")
def api_generate_sfx(req: SFXRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        if req.mode == "dsp":
            progress(f"Synthesizing DSP SFX ({req.preset})...", 40)
            return generate_dsp_sfx(preset=req.preset, duration_sec=req.duration_sec)
        if req.mode == "colab":
            progress("Generating AI SFX on Free Colab T4 GPU...", 30)
            return colab_generate_audio("generate_sfx", req.prompt, req.duration_sec)
        progress("Generating AI SFX locally (AudioLDM)...", 25)
        return generate_ai_sfx(
            prompt=req.prompt,
            duration_sec=req.duration_sec,
            num_inference_steps=req.steps,
        )

    return {"job_id": _submit_job("sfx", _task)}


@app.post("/api/audio/mix")
def api_mix_audio(req: MixRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress("Mixing Voice + Music + SFX with FFmpeg...", 40)
        return mix_audio_tracks(
            voice_path=_resolve_output_rel(req.voice_rel),
            music_path=_resolve_output_rel(req.music_rel),
            sfx_path=_resolve_output_rel(req.sfx_rel),
            music_volume=req.music_volume,
            sfx_volume=req.sfx_volume,
            target_duration=req.target_duration,
        )

    return {"job_id": _submit_job("audio_mix", _task)}


@app.post("/api/generate/image")
def api_generate_image(req: ImageRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        enh = enhance_prompt(req.prompt, style=req.style, for_video=False)
        neg = req.negative_prompt if req.style == "none" else enh["negative_prompt"]
        if req.model_choice == "colab":
            progress("Generating AI Image on Free Colab GPU...", 30)
            return colab_generate_image(
                prompt=enh["prompt"],
                width=req.width,
                height=req.height,
                steps=req.steps or 4,
            )
        progress(f"Generating HD AI Image locally ({req.model_choice})...", 25)
        return generate_ai_image(
            prompt=enh["prompt"],
            negative_prompt=neg,
            model_choice=req.model_choice,
            width=req.width,
            height=req.height,
            steps=req.steps,
            seed=req.seed,
        )

    return {"job_id": _submit_job("image", _task)}


@app.post("/api/generate/video")
def api_generate_video(req: VideoRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        enh = enhance_prompt(req.prompt, style=req.style, for_video=True)
        vis_prompt = enh["prompt"]
        neg = req.negative_prompt if req.style == "none" else enh["negative_prompt"]

        if req.backend.startswith("colab_"):
            model_id = req.backend.replace("colab_", "")
            progress(f"Generating HD AI Video on Free Colab T4 ({model_id})...", 25)
            return colab_generate_video(
                prompt=vis_prompt,
                model_id=model_id,
                num_frames=max(33, req.num_frames),
                steps=req.steps or 24,
                width=832,
                height=480,
                upscale_hd=True,
            )
        if req.backend in ("local_animatediff_lightning", "local_animatediff", "local_animatediff_anime"):
            variant = "classic" if req.backend == "local_animatediff" else "lightning"
            eff_style = "anime" if req.backend == "local_animatediff_anime" and not is_animation_style(req.style) else req.style
            if req.width > req.height:
                aw, ah = 512, 288
            elif req.height > req.width:
                aw, ah = 288, 512
            else:
                aw, ah = 384, 384
            progress(f"Generating AI Animation ({eff_style}, {variant}) + 24fps Optical Flow...", 20)
            return generate_local_animatediff_video(
                prompt=vis_prompt,
                negative_prompt=neg,
                variant=variant,
                base_style=eff_style,
                motion=req.motion,
                seamless_loop=True,
                num_frames=req.num_frames,
                steps=req.steps,
                width=aw,
                height=ah,
                target_width=req.width,
                target_height=req.height,
                seed=req.seed,
            )
        if req.backend == "local_cartoon_2d":
            eff_style = req.style if is_animation_style(req.style) else "anime"
            gw, gh = (768, 432) if req.width > req.height else ((432, 768) if req.height > req.width else (512, 512))
            progress(f"Painting 2D {eff_style} scene & compositing layered cel motion...", 25)
            bg_img = generate_ai_image(
                prompt=vis_prompt,
                negative_prompt=neg,
                model_choice="mistoon-anime",
                width=gw,
                height=gh,
                steps=req.steps or 20,
                seed=req.seed,
            )
            progress("Rendering 2D parallax + particles + camera rig...", 70)
            return animate_2d_layered_shot(
                background_path=Path(bg_img["file_path"]),
                duration_sec=req.duration_sec,
                width=req.width,
                height=req.height,
                fps=24,
                motion=req.motion,
                style=eff_style,
                subtitle=req.subtitle,
            )
        # local_cinema (style-matched MistoonAnime / Realistic Vision) or local_storyboard (SD-Turbo) + 30fps HD motion
        use_realistic = req.backend == "local_cinema"
        model_choice = (
            "mistoon-anime"
            if (use_realistic and is_animation_style(req.style))
            else ("realistic" if use_realistic else "sd-turbo")
        )
        progress(f"Generating HD keyframe ({model_choice})...", 30)
        if req.width > req.height:
            gw, gh = (768, 432) if use_realistic else (640, 360)
        elif req.height > req.width:
            gw, gh = (432, 768) if use_realistic else (360, 640)
        else:
            gw, gh = 512, 512
        img_res = generate_ai_image(
            prompt=vis_prompt,
            negative_prompt=neg,
            model_choice=model_choice,
            width=gw,
            height=gh,
            steps=req.steps or (20 if use_realistic else 4),
            seed=req.seed,
        )
        progress("Rendering 30fps HD eased motion clip (FFmpeg)...", 70)
        clip = animate_image_ken_burns(
            image_path=Path(img_res["file_path"]),
            duration_sec=req.duration_sec,
            width=req.width,
            height=req.height,
            fps=30,
            motion=req.motion,
            subtitle=req.subtitle,
        )
        return {
            "file_path": str(clip),
            "filename": clip.name,
            "width": req.width,
            "height": req.height,
            "duration_sec": req.duration_sec,
            "model": f"{img_res['model']} + 30fps HD Motion",
        }

    return {"job_id": _submit_job("video", _task)}


@app.post("/api/generate/film")
def api_generate_film(req: FullFilmRequest):
    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        scenes = [s.model_dump() for s in req.scenes] if req.scenes else None
        return run_full_production(
            prompt=req.prompt,
            scenes=scenes,
            style=req.style,
            tts_engine=req.tts_engine,
            voice=req.voice,
            music_prompt=req.music_prompt,
            sfx_mode=req.sfx_mode,
            sfx_prompt_or_preset=req.sfx_prompt_or_preset,
            video_backend=req.video_backend,
            transition=req.transition,
            transition_dur=req.transition_dur,
            width=req.width,
            height=req.height,
            include_subtitles=req.include_subtitles,
            progress_cb=progress,
        )

    return {"job_id": _submit_job("full_film", _task)}


@app.get("/api/gallery")
def list_gallery():
    items: List[Dict[str, Any]] = []
    buckets = [
        ("video", VIDEO_OUT_DIR, {".mp4", ".webm"}),
        ("film", PROJECT_OUT_DIR, {".mp4"}),
        ("image", IMAGE_OUT_DIR, {".png", ".jpg", ".webp"}),
        ("audio", AUDIO_OUT_DIR, {".wav", ".mp3"}),
    ]
    for kind, folder, exts in buckets:
        if not folder.exists():
            continue
        for p in folder.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in exts:
                continue
            if kind == "film" and not p.name.startswith("ai_studio_film_"):
                continue
            st = p.stat()
            items.append(
                {
                    "kind": kind,
                    "filename": p.name,
                    "url": _to_output_url(str(p)),
                    "size_kb": round(st.st_size / 1024, 1),
                    "mtime": st.st_mtime,
                }
            )
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return {"items": items[:80]}


@app.delete("/api/gallery/item")
def delete_gallery_item(url: str):
    p = _resolve_output_rel(url)
    if p and p.exists():
        p.unlink()
        return {"deleted": True}
    raise HTTPException(status_code=404, detail="Item not found")


@app.get("/api/tunnel/status")
def api_tunnel_status():
    return get_tunnel_status()


@app.post("/api/tunnel/start")
def api_tunnel_start():
    return start_tunnel(7860)


@app.post("/api/tunnel/stop")
def api_tunnel_stop():
    stop_tunnel()
    return get_tunnel_status()
