"""
Configuration and D-drive cache pinning for AI Media Studio.
All HuggingFace, PyTorch, temporary, and output directories live inside D:/AI_Media_Studio
so the C: drive stays clean.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Dict, Any

BASE_DIR = Path(__file__).resolve().parent.parent
BIN_DIR = BASE_DIR / "bin"
CACHE_DIR = BASE_DIR / "cache"
MODELS_DIR = BASE_DIR / "models"
OUTPUTS_DIR = BASE_DIR / "outputs"
AUDIO_OUT_DIR = OUTPUTS_DIR / "audio"
IMAGE_OUT_DIR = OUTPUTS_DIR / "images"
VIDEO_OUT_DIR = OUTPUTS_DIR / "videos"
PROJECT_OUT_DIR = OUTPUTS_DIR / "projects"
PROJECTS_DIR = BASE_DIR / "projects"
DB_PATH = BASE_DIR / "studio.db"
FRONTEND_DIR = BASE_DIR / "frontend"
COLAB_DIR = BASE_DIR / "colab"
STATE_FILE = BASE_DIR / "studio_settings.json"


def configure_environment() -> None:
    """Pin all ML caches and temporary files onto D:\\AI_Media_Studio\\cache."""
    hf_dir = CACHE_DIR / "hf"
    torch_dir = CACHE_DIR / "torch"
    pip_dir = CACHE_DIR / "pip"
    tmp_dir = CACHE_DIR / "tmp"
    xdg_dir = CACHE_DIR / "xdg"

    for d in (
        BIN_DIR,
        CACHE_DIR,
        MODELS_DIR,
        MODELS_DIR / "kokoro",
        OUTPUTS_DIR,
        AUDIO_OUT_DIR,
        IMAGE_OUT_DIR,
        VIDEO_OUT_DIR,
        PROJECT_OUT_DIR,
        PROJECTS_DIR,
        hf_dir,
        torch_dir,
        pip_dir,
        tmp_dir,
        xdg_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    os.environ["HF_HOME"] = str(hf_dir)
    os.environ["HF_HUB_CACHE"] = str(hf_dir / "hub")
    os.environ["TRANSFORMERS_CACHE"] = str(hf_dir / "transformers")
    os.environ["TORCH_HOME"] = str(torch_dir)
    os.environ["XDG_CACHE_HOME"] = str(xdg_dir)
    os.environ["PIP_CACHE_DIR"] = str(pip_dir)
    os.environ["TEMP"] = str(tmp_dir)
    os.environ["TMP"] = str(tmp_dir)
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"

    # Prefer IPv4 on Windows networks where IPv6 routes to HuggingFace CDN reset intermittently
    try:
        import httpx2
        from huggingface_hub import set_client_factory
        from huggingface_hub.utils._http import hf_request_event_hook

        def _ipv4_hf_client() -> httpx2.Client:
            return httpx2.Client(
                transport=httpx2.HTTPTransport(local_address="0.0.0.0", retries=3),
                event_hooks={"request": [hf_request_event_hook]},
                follow_redirects=True,
                timeout=httpx2.Timeout(connect=20.0, read=60.0, write=30.0, pool=20.0),
            )

        set_client_factory(_ipv4_hf_client)
    except Exception:
        pass


def get_ffmpeg_path() -> str:
    """Locate bundled FFmpeg executable on D: or fall back to system PATH / imageio-ffmpeg."""
    local_ffmpeg = BIN_DIR / "ffmpeg.exe"
    if local_ffmpeg.exists():
        return str(local_ffmpeg)
    which = shutil.which("ffmpeg")
    if which:
        return which
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


MODEL_CATALOG: Dict[str, Dict[str, Any]] = {
    "sd-turbo": {
        "name": "SD-Turbo (Fast Local Image AI)",
        "repo_id": "stabilityai/sd-turbo",
        "kind": "image",
        "size_hint": "~2.6 GB (fp16)",
        "vram_hint": "~2.5 GB VRAM (GTX 1650 Ready)",
        "target": "local",
        "description": "Fast 1-4 step photorealistic & stylized text-to-image model tuned for 4 GB VRAM.",
    },
    "realistic-vision-v51": {
        "name": "Realistic Vision V5.1 (Photorealistic HD Base)",
        "repo_id": "stablediffusionapi/realistic-vision-v51",
        "kind": "image_and_video",
        "size_hint": "~2.0 GB",
        "vram_hint": "~730 MB-2.5 GB VRAM (GTX 1650 Ready)",
        "target": "local",
        "description": "Photorealistic cinema base model for lifelike scenes and AnimateDiff-Lightning videos.",
    },
    "mistoon-anime": {
        "name": "Mistoon Anime V2 (2D Anime & Cartoon Base)",
        "repo_id": "Yntec/mistoonAnime2",
        "kind": "image_and_video",
        "size_hint": "~2.0 GB (fp16)",
        "vram_hint": "~1.5-2.5 GB VRAM w/ CPU offload (GTX 1650 Ready)",
        "target": "local",
        "description": "Dedicated vibrant 2D anime and cartoon cel-shaded SD 1.5 checkpoint for frames & AnimateDiff-Lightning video.",
    },
    "animatediff-lightning": {
        "name": "AnimateDiff-Lightning (8-Step Cinema Motion)",
        "repo_id": "ByteDance/AnimateDiff-Lightning",
        "kind": "video",
        "size_hint": "~866 MB",
        "vram_hint": "~1.5-2.5 GB VRAM w/ CPU offload (GTX 1650)",
        "target": "local",
        "description": "ByteDance fast distilled motion adapter for sharp, low-flicker realistic local AI video.",
    },
    "sd15-dreamshaper": {
        "name": "DreamShaper 8 (SD 1.5 Local Base)",
        "repo_id": "Lykon/dreamshaper-8",
        "kind": "image_and_video",
        "size_hint": "~2.1 GB (fp16)",
        "vram_hint": "~2.5-3.4 GB VRAM (GTX 1650 Ready)",
        "target": "local",
        "description": "Artistic SD 1.5 base used both for high-detail images and local AnimateDiff video.",
    },
    "animatediff-v15": {
        "name": "AnimateDiff Motion Adapter v1.5.2",
        "repo_id": "guoyww/animatediff-motion-adapter-v1-5-2",
        "kind": "video",
        "size_hint": "~1.8 GB (fp16)",
        "vram_hint": "~3.4 GB VRAM w/ CPU offload (GTX 1650)",
        "target": "local",
        "description": "True local AI diffusion video generator paired with DreamShaper 8.",
    },
    "musicgen-small": {
        "name": "MusicGen Small (Local AI Music)",
        "repo_id": "facebook/musicgen-small",
        "kind": "music",
        "size_hint": "~1.9 GB",
        "vram_hint": "~1.5 GB VRAM (GTX 1650 Ready)",
        "target": "local",
        "description": "Meta 300M transformer generating instrumental music from text prompts.",
    },
    "audioldm-sfx": {
        "name": "AudioLDM Small v2 (Local AI SFX)",
        "repo_id": "cvssp/audioldm-s-full-v2",
        "kind": "sfx",
        "size_hint": "~1.8 GB",
        "vram_hint": "~1.8 GB VRAM (GTX 1650 Ready)",
        "target": "local",
        "description": "Latent diffusion sound effects generator (rain, footsteps, thunder, sci-fi, foley).",
    },
    "mms-tts-hin": {
        "name": "MMS-TTS Hindi (Offline Hindi Voice)",
        "repo_id": "facebook/mms-tts-hin",
        "kind": "tts",
        "size_hint": "~145 MB",
        "vram_hint": "CPU / <0.5 GB",
        "target": "local",
        "description": "100% offline Meta VITS Hindi speech synthesizer.",
    },
    "kokoro-onnx": {
        "name": "Kokoro 82M ONNX (Offline Neural TTS)",
        "repo_id": "onnx-community/Kokoro-82M-v1.0-ONNX",
        "kind": "tts",
        "size_hint": "~330 MB",
        "vram_hint": "CPU real-time",
        "target": "local",
        "description": "Ultra-natural offline 82M neural voice synthesizer (no internet, no credits).",
    },
    "colab-wan21": {
        "name": "Wan 2.1 T2V 1.3B (Colab Free T4 GPU)",
        "repo_id": "Wan-AI/Wan2.1-T2V-1.3B-Diffusers",
        "kind": "video",
        "size_hint": "Runs on Google Colab",
        "vram_hint": "~10-14 GB VRAM (Free Colab T4 16GB)",
        "target": "colab",
        "description": "High-motion cinema AI video generation executed on your free Colab T4 GPU notebook.",
    },
}
