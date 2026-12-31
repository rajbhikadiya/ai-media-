"""
Free-First Model Registry, Real Weight Verification, License Tracking & Hardware Profiling.
Separately tracks code license vs model weight license and checks actual downloaded files
(never trusting incomplete snapshots).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, List

from backend.config import CACHE_DIR, MODELS_DIR
from backend.engines.colab_client import check_colab_health, get_colab_url
from backend.engines.gpu_manager import gpu_slot

MODEL_REGISTRY: Dict[str, Dict[str, Any]] = {
    "sd-turbo": {
        "name": "SD-Turbo (Fast Local Image AI)",
        "task_types": ["image", "storyboard", "character_ref", "env_ref"],
        "repo_id": "stabilityai/sd-turbo",
        "target": "local_gpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 1800,
        "min_ram_gb": 8.0,
        "est_size_gb": 2.6,
        "quality_score": 72,
        "speed_score": 96,
        "code_license": "MIT (Diffusers)",
        "weight_license": "Stability AI Non-Commercial Research Community License",
        "commercial_safe": False,
        "license_notes": "Review Stability AI license terms before commercial distribution.",
        "required_patterns": ["unet/diffusion_pytorch_model.fp16.safetensors", "vae/diffusion_pytorch_model.fp16.safetensors"],
        "description": "Fast 1-4 step distilled image generator tuned for 4 GB VRAM.",
    },
    "realistic-vision-v51": {
        "name": "Realistic Vision V5.1 (Photorealistic HD)",
        "task_types": ["image", "storyboard", "character_ref", "env_ref"],
        "repo_id": "stablediffusionapi/realistic-vision-v51",
        "target": "local_gpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 1800,
        "min_ram_gb": 8.0,
        "est_size_gb": 2.0,
        "quality_score": 90,
        "speed_score": 70,
        "code_license": "Apache-2.0 (Diffusers)",
        "weight_license": "CreativeML Open RAIL++-M",
        "commercial_safe": True,
        "license_notes": "Open RAIL++-M permits general creative use; verify attribution/use restrictions.",
        "required_patterns": ["unet/diffusion_pytorch_model.safetensors", "vae/diffusion_pytorch_model.safetensors"],
        "description": "Photorealistic SD 1.5 cinema checkpoint for lifelike characters, environments & storyboards.",
    },
    "mistoon-anime": {
        "name": "Mistoon Anime V2 (2D Anime & Cartoon SD1.5)",
        "task_types": ["image", "storyboard", "character_ref", "env_ref"],
        "repo_id": "Yntec/mistoonAnime2",
        "target": "local_gpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 1800,
        "min_ram_gb": 8.0,
        "est_size_gb": 2.03,
        "quality_score": 91,
        "speed_score": 74,
        "code_license": "Apache-2.0 (Diffusers)",
        "weight_license": "CreativeML Open RAIL-M",
        "commercial_safe": True,
        "license_notes": "CreativeML Open RAIL-M open model weights; fp16 safetensors (~2.03 GB).",
        "required_patterns": [
            "unet/diffusion_pytorch_model.fp16.safetensors",
            "vae/diffusion_pytorch_model.fp16.safetensors",
        ],
        "description": "Dedicated 2D anime, studio cel-shading & colorful cartoon checkpoint compatible with AnimateDiff-Lightning.",
    },
    "sd15-dreamshaper": {
        "name": "DreamShaper 8 (Artistic SD 1.5)",
        "task_types": ["image", "storyboard", "character_ref"],
        "repo_id": "Lykon/dreamshaper-8",
        "target": "local_gpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 1800,
        "min_ram_gb": 8.0,
        "est_size_gb": 2.1,
        "quality_score": 84,
        "speed_score": 72,
        "code_license": "Apache-2.0 (Diffusers)",
        "weight_license": "CreativeML Open RAIL-M",
        "commercial_safe": True,
        "license_notes": "CreativeML Open RAIL-M open model weights.",
        "required_patterns": ["unet/diffusion_pytorch_model.fp16.safetensors", "vae/diffusion_pytorch_model.fp16.safetensors"],
        "description": "Stylized artistic SD 1.5 checkpoint for fantasy and illustrated scenes.",
    },
    "animatediff-lightning": {
        "name": "AnimateDiff-Lightning (8-Step Local Video)",
        "task_types": ["video"],
        "repo_id": "ByteDance/AnimateDiff-Lightning",
        "target": "local_gpu",
        "supports_cpu_fallback": False,
        "min_vram_mb": 2400,
        "min_ram_gb": 10.0,
        "est_size_gb": 0.9,
        "quality_score": 88,
        "speed_score": 68,
        "code_license": "Apache-2.0 (Diffusers)",
        "weight_license": "Apache-2.0 (ByteDance AnimateDiff-Lightning)",
        "commercial_safe": True,
        "license_notes": "Requires realistic-vision-v51 or mistoon-anime base weights.",
        "required_files": ["animatediff_lightning_8step_diffusers.safetensors"],
        "requires_models": ["realistic-vision-v51"],
        "description": "8-step distilled motion adapter paired automatically with MistoonAnime (anime/cartoon) or Realistic Vision.",
    },
    "cartoon-2d-animator": {
        "name": "2D Layered Cel & Rig Animator (Built-in)",
        "task_types": ["video"],
        "repo_id": "builtin:animator_2d",
        "target": "local_cpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 0,
        "min_ram_gb": 2.0,
        "est_size_gb": 0.0,
        "quality_score": 64,
        "speed_score": 94,
        "code_license": "MIT (PIL / NumPy / FFmpeg)",
        "weight_license": "No extra video weights required",
        "commercial_safe": True,
        "license_notes": "Flicker-free layered parallax background, character cutout acting, squash/stretch, particles & speech sync.",
        "builtin": True,
        "description": "Controlled 2D cartoon & anime animation keeping exact Character Bible identity across shots.",
    },
    "local-cinema-motion": {
        "name": "Local Cinema Motion (Keyframe + 30fps Camera)",
        "task_types": ["video"],
        "repo_id": "stablediffusionapi/realistic-vision-v51",
        "target": "local_gpu",
        "supports_cpu_fallback": False,
        "min_vram_mb": 1200,
        "min_ram_gb": 6.0,
        "est_size_gb": 2.0,
        "quality_score": 78,
        "speed_score": 88,
        "code_license": "MIT / GPL-compatible (FFmpeg)",
        "weight_license": "CreativeML Open RAIL++-M",
        "commercial_safe": True,
        "license_notes": "Reliable local fallback converting approved storyboards into smooth 30fps HD clips.",
        "required_patterns": ["unet/diffusion_pytorch_model.safetensors"],
        "description": "Deterministic 30fps eased camera motion & sharpening from approved HD keyframes.",
    },
    "ffmpeg-kenburns-fallback": {
        "name": "FFmpeg Deterministic Storyboard Animator",
        "task_types": ["video"],
        "repo_id": "builtin:ffmpeg",
        "target": "local_cpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 0,
        "min_ram_gb": 2.0,
        "est_size_gb": 0.0,
        "quality_score": 65,
        "speed_score": 99,
        "code_license": "LGPL/GPL (FFmpeg)",
        "weight_license": "No AI weights required",
        "commercial_safe": True,
        "license_notes": "Zero-VRAM non-AI deterministic video fallback.",
        "builtin": True,
        "description": "Always-available CPU motion compiler turning approved frames into HD video.",
    },
    "colab-wan21": {
        "name": "Wan 2.1 T2V 1.3B (Colab Free T4 GPU)",
        "task_types": ["video"],
        "repo_id": "Wan-AI/Wan2.1-T2V-1.3B-Diffusers",
        "target": "colab_worker",
        "supports_cpu_fallback": False,
        "min_vram_mb": 12000,
        "min_ram_gb": 12.0,
        "est_size_gb": 0.0,
        "quality_score": 95,
        "speed_score": 60,
        "code_license": "Apache-2.0",
        "weight_license": "Apache-2.0 (Wan-AI)",
        "commercial_safe": True,
        "license_notes": "Runs remotely on user's temporary free Google Colab T4 session.",
        "description": "High-motion open-weights cinema text-to-video executed on Google Colab T4.",
    },
    "colab-ltx-i2v": {
        "name": "LTX-Video I2V (Colab Free T4 Shot Chaining)",
        "task_types": ["video", "i2v"],
        "repo_id": "Lightricks/LTX-Video",
        "target": "colab_worker",
        "supports_cpu_fallback": False,
        "min_vram_mb": 12000,
        "min_ram_gb": 12.0,
        "est_size_gb": 0.0,
        "quality_score": 92,
        "speed_score": 70,
        "code_license": "Apache-2.0",
        "weight_license": "LTX-Video Open Weights License",
        "commercial_safe": True,
        "license_notes": "Verify Lightricks LTX-Video weight license for large-scale commercial use.",
        "description": "Animates approved storyboard images directly on Free Colab T4.",
    },
    "musicgen-small": {
        "name": "MusicGen Small (Local AI Music)",
        "task_types": ["music"],
        "repo_id": "facebook/musicgen-small",
        "target": "local_gpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 2000,
        "min_ram_gb": 6.0,
        "est_size_gb": 2.4,
        "quality_score": 86,
        "speed_score": 80,
        "code_license": "MIT (Transformers / AudioCraft)",
        "weight_license": "CC-BY-NC 4.0 (Meta MusicGen)",
        "commercial_safe": False,
        "license_notes": "Meta MusicGen weights are CC-BY-NC 4.0 (non-commercial).",
        "required_patterns": ["model.safetensors"],
        "description": "300M transformer generating instrumental soundtrack stems locally.",
    },
    "audioldm-sfx": {
        "name": "AudioLDM Small v2 (Local AI SFX)",
        "task_types": ["sfx"],
        "repo_id": "cvssp/audioldm-s-full-v2",
        "target": "local_gpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 1200,
        "min_ram_gb": 6.0,
        "est_size_gb": 1.6,
        "quality_score": 85,
        "speed_score": 82,
        "code_license": "Apache-2.0 (Diffusers)",
        "weight_license": "CC-BY-NC-SA 4.0 (CVSSP AudioLDM)",
        "commercial_safe": False,
        "license_notes": "AudioLDM research weights carry non-commercial CC-BY-NC-SA 4.0 terms.",
        "required_patterns": ["unet/diffusion_pytorch_model.safetensors", "vae/diffusion_pytorch_model.safetensors"],
        "description": "Latent diffusion sound effects generator for foley and ambience.",
    },
    "dsp-sfx": {
        "name": "Procedural DSP SFX Synthesizer (Built-in)",
        "task_types": ["sfx", "ambience"],
        "repo_id": "builtin:dsp",
        "target": "local_cpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 0,
        "min_ram_gb": 1.0,
        "est_size_gb": 0.0,
        "quality_score": 72,
        "speed_score": 100,
        "code_license": "MIT (Local DSP / NumPy)",
        "weight_license": "No AI weights required",
        "commercial_safe": True,
        "license_notes": "100% deterministic offline procedural audio synthesis.",
        "builtin": True,
        "description": "Instant zero-VRAM sound effects (rain, river, thunder, temple bell, wind, fire, etc.).",
    },
    "edge-tts": {
        "name": "Edge Neural TTS (Free Online Voices)",
        "task_types": ["tts"],
        "repo_id": "online:edge-tts",
        "target": "local_cpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 0,
        "min_ram_gb": 1.0,
        "est_size_gb": 0.0,
        "quality_score": 92,
        "speed_score": 95,
        "code_license": "GPL-3.0 (edge-tts client)",
        "weight_license": "Hosted Microsoft Edge TTS service",
        "commercial_safe": False,
        "license_notes": "Free zero-credit online voice endpoint; offline fallback uses Kokoro/MMS.",
        "builtin": True,
        "description": "Multilingual Hindi & English neural speech synthesis without API keys.",
    },
    "kokoro-onnx": {
        "name": "Kokoro 82M ONNX (Offline Neural TTS)",
        "task_types": ["tts"],
        "repo_id": "onnx-community/Kokoro-82M-v1.0-ONNX",
        "target": "local_cpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 0,
        "min_ram_gb": 2.0,
        "est_size_gb": 0.34,
        "quality_score": 90,
        "speed_score": 94,
        "code_license": "MIT (kokoro-onnx)",
        "weight_license": "Apache-2.0 (Kokoro-82M)",
        "commercial_safe": True,
        "license_notes": "Permissive Apache-2.0 offline neural English TTS weights.",
        "required_kokoro": True,
        "description": "Fast 100% offline 82M neural English speech synthesizer.",
    },
    "mms-tts-hin": {
        "name": "Meta MMS-TTS Hindi (Offline Voice)",
        "task_types": ["tts"],
        "repo_id": "facebook/mms-tts-hin",
        "target": "local_cpu",
        "supports_cpu_fallback": True,
        "min_vram_mb": 0,
        "min_ram_gb": 2.0,
        "est_size_gb": 0.15,
        "quality_score": 80,
        "speed_score": 92,
        "code_license": "Apache-2.0 (Transformers)",
        "weight_license": "CC-BY-NC 4.0 (Meta MMS)",
        "commercial_safe": False,
        "license_notes": "Offline VITS Hindi weights (CC-BY-NC 4.0).",
        "required_patterns": ["model.safetensors"],
        "description": "100% offline Hindi neural speech synthesizer.",
    },
}


def is_model_installed(model_key: str) -> bool:
    """Verify actual model weights exist (rejecting partial/metadata-only directories)."""
    spec = MODEL_REGISTRY.get(model_key)
    if not spec:
        return False
    if spec.get("builtin"):
        return True
    if spec.get("target") == "colab_worker":
        return False
    if spec.get("required_kokoro"):
        kdir = MODELS_DIR / "kokoro"
        return (kdir / "kokoro-v1.0.onnx").exists() and (kdir / "kokoro-v1.0.onnx").stat().st_size > 100_000_000 and (
            kdir / "voices-v1.0.bin"
        ).exists()

    hub_dir = CACHE_DIR / "hf" / "hub"
    snap_root = hub_dir / ("models--" + spec["repo_id"].replace("/", "--")) / "snapshots"
    if not snap_root.exists():
        return False
    snaps = [p for p in snap_root.iterdir() if p.is_dir()]
    if not snaps:
        return False

    latest = max(snaps, key=lambda p: p.stat().st_mtime)

    for req_file in spec.get("required_files", []):
        p = latest / req_file
        if not p.exists() or p.stat().st_size < 1_000_000:
            return False

    for req_pat in spec.get("required_patterns", []):
        matches = list(latest.glob(req_pat))
        if not matches or all(m.stat().st_size < 1_000_000 for m in matches):
            return False

    for dep in spec.get("requires_models", []):
        if not is_model_installed(dep):
            return False

    return True


def probe_hardware(check_colab: bool = False) -> Dict[str, Any]:
    """Inspect local CPU RAM, NVIDIA VRAM, Disk D:/C:, and optional Colab worker."""
    gpu = gpu_slot.get_device_info()
    ram_total_gb = 0.0
    ram_avail_gb = 0.0
    try:
        import psutil
        vm = psutil.virtual_memory()
        ram_total_gb = round(vm.total / (1024 ** 3), 2)
        ram_avail_gb = round(vm.available / (1024 ** 3), 2)
    except Exception:
        pass

    try:
        d_usage = shutil.disk_usage("D:\\")
        d_free = round(d_usage.free / (1024 ** 3), 2)
    except Exception:
        d_free = 0.0

    colab_info: Dict[str, Any] = {"connected": False, "url": get_colab_url()}
    if check_colab and colab_info["url"]:
        colab_info = check_colab_health(colab_info["url"])

    return {
        "gpu": gpu,
        "ram_total_gb": ram_total_gb,
        "ram_available_gb": ram_avail_gb,
        "disk_d_free_gb": d_free,
        "colab": colab_info,
    }


def list_registry_status(check_colab: bool = False) -> List[Dict[str, Any]]:
    hw = probe_hardware(check_colab=check_colab)
    vram_mb = int(hw["gpu"].get("total_vram_mb") or 0)
    colab_ok = bool(hw["colab"].get("connected"))
    rows: List[Dict[str, Any]] = []

    for key, spec in MODEL_REGISTRY.items():
        installed = is_model_installed(key)
        target = spec["target"]
        if target == "colab_worker":
            feasible = colab_ok
            reason = "Colab T4 connected" if colab_ok else "Connect Colab GPU worker to use"
        elif target == "local_cpu":
            feasible = True
            reason = "Runs locally on CPU"
        else:
            if hw["gpu"].get("cuda_available") and vram_mb >= spec["min_vram_mb"]:
                feasible = True
                reason = f"Fits local GPU ({vram_mb} MB VRAM)"
            elif hw["gpu"].get("cuda_available"):
                # Sequential offload allows 4 GB cards to run ~2.4 GB models cleanly
                feasible = vram_mb >= 3500 and spec["min_vram_mb"] <= 3000
                reason = "Runs with sequential CPU offload" if feasible else f"Needs {spec['min_vram_mb']} MB VRAM"
            elif spec.get("supports_cpu_fallback"):
                feasible = True
                reason = "Runs on CPU fallback (slower)"
            else:
                feasible = False
                reason = "Requires CUDA GPU"

        rows.append(
            {
                "key": key,
                **spec,
                "installed": installed,
                "feasible": feasible,
                "feasibility_reason": reason,
            }
        )
    return rows
