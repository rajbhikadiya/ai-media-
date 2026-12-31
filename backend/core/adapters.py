"""
Unified Adapter Contract connecting the Workflow Orchestrator & Task Scheduler
to local and Colab AI engines without duplicating generation logic.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Optional

from backend.engines.audio_engine import (
    DSP_SFX_PRESETS,
    generate_ai_music,
    generate_ai_sfx,
    generate_dsp_sfx,
)
from backend.engines.colab_client import (
    colab_generate_audio,
    colab_generate_i2v,
    colab_generate_image,
    colab_generate_video,
)
from backend.engines.animator_2d import animate_2d_layered_shot
from backend.engines.image_video_engine import (
    animate_image_ken_burns,
    generate_ai_image,
    generate_local_animatediff_video,
)
from backend.engines.tts_engine import synthesize_speech


class BaseModelAdapter(ABC):
    """Contract every specialized model adapter implements."""

    @abstractmethod
    def run(self, model_key: str, params: Dict[str, Any], out_path: Path) -> Dict[str, Any]:
        """Execute generation and return standardized metadata including file_path & compute_sec."""


class ImageAdapter(BaseModelAdapter):
    def run(self, model_key: str, params: Dict[str, Any], out_path: Path) -> Dict[str, Any]:
        t0 = time.time()
        choice_map = {
            "realistic-vision-v51": "realistic",
            "mistoon-anime": "mistoon-anime",
            "sd15-dreamshaper": "dreamshaper",
            "sd-turbo": "sd-turbo",
        }
        if model_key == "colab-sdxl":
            res = colab_generate_image(
                prompt=params["prompt"],
                width=int(params.get("width") or 1024),
                height=int(params.get("height") or 576),
                out_path=out_path,
            )
        else:
            res = generate_ai_image(
                prompt=params["prompt"],
                negative_prompt=params.get("negative_prompt") or "blurry, deformed, watermark",
                model_choice=choice_map.get(model_key, "sd-turbo"),
                width=int(params.get("width") or 768),
                height=int(params.get("height") or 432),
                steps=params.get("steps"),
                seed=params.get("seed"),
                out_path=out_path,
            )
        res["compute_sec"] = round(time.time() - t0, 2)
        res["model_key"] = model_key
        return res


class VideoAdapter(BaseModelAdapter):
    def run(self, model_key: str, params: Dict[str, Any], out_path: Path) -> Dict[str, Any]:
        t0 = time.time()
        width = int(params.get("width") or 1280)
        height = int(params.get("height") or 720)
        duration = float(params.get("duration_sec") or 5.0)
        storyboard_path = params.get("storyboard_path")
        subtitle = params.get("subtitle")

        if model_key == "colab-wan21":
            res = colab_generate_video(
                prompt=params["prompt"],
                model_id="wan21",
                num_frames=int(params.get("num_frames") or 49),
                steps=int(params.get("steps") or 24),
                upscale_hd=True,
                out_path=out_path,
            )
        elif model_key == "colab-ltx-i2v" and storyboard_path and Path(storyboard_path).exists():
            res = colab_generate_i2v(
                image_path=Path(storyboard_path),
                prompt=params["prompt"],
                num_frames=int(params.get("num_frames") or 49),
                steps=int(params.get("steps") or 24),
                upscale_hd=True,
                out_path=out_path,
            )
        elif model_key == "animatediff-lightning":
            aw, ah = (512, 288) if width > height else ((288, 512) if height > width else (384, 384))
            init_sb = Path(storyboard_path) if (storyboard_path and Path(storyboard_path).exists()) else None
            res = generate_local_animatediff_video(
                prompt=params["prompt"],
                negative_prompt=params.get("negative_prompt") or "blurry, flicker, deformed, watermark",
                variant="lightning",
                base_style=params.get("style") or "cinema",
                init_image_path=init_sb,
                motion=params.get("motion") or "zoom_in",
                seamless_loop=True,
                num_frames=int(params.get("num_frames") or 16),
                steps=int(params.get("steps") or 8),
                width=aw,
                height=ah,
                target_width=width,
                target_height=height,
                seed=params.get("seed"),
                out_path=out_path,
            )
        elif model_key == "cartoon-2d-animator":
            bg_raw = params.get("env_ref_path") or storyboard_path
            bg_path = Path(bg_raw) if (bg_raw and Path(bg_raw).exists()) else None
            if bg_path is None:
                bg_path = out_path.with_suffix(".bg2d.png")
                gw, gh = (768, 432) if width > height else ((432, 768) if height > width else (512, 512))
                st = (params.get("style") or "anime").lower()
                generate_ai_image(
                    prompt=params["prompt"],
                    negative_prompt=params.get("negative_prompt") or "blurry, deformed",
                    model_choice="mistoon-anime" if st in ("anime", "ghibli", "cartoon", "pixar_3d") else "sd-turbo",
                    width=gw,
                    height=gh,
                    out_path=bg_path,
                )
            char_raw = params.get("character_ref_path")
            char_path = Path(char_raw) if (char_raw and Path(char_raw).exists()) else None
            voice_raw = params.get("voice_path")
            voice_path = Path(voice_raw) if (voice_raw and Path(voice_raw).exists()) else None
            res = animate_2d_layered_shot(
                background_path=bg_path,
                character_path=char_path,
                voice_path=voice_path,
                duration_sec=duration,
                width=width,
                height=height,
                fps=24,
                motion=params.get("motion") or "zoom_in",
                style=(params.get("style") or "anime").lower(),
                subtitle=subtitle,
                out_path=out_path,
            )
        else:
            # local-cinema-motion or ffmpeg-kenburns-fallback: animate approved storyboard frame (or generate one)
            src_img = Path(storyboard_path) if (storyboard_path and Path(storyboard_path).exists()) else None
            if src_img is None:
                src_img = out_path.with_suffix(".keyframe.png")
                gw, gh = (768, 432) if width > height else ((432, 768) if height > width else (512, 512))
                st = (params.get("style") or "cinema").lower()
                m_ch = (
                    "mistoon-anime"
                    if st in ("anime", "ghibli", "cartoon", "pixar_3d")
                    else ("realistic" if model_key == "local-cinema-motion" else "sd-turbo")
                )
                generate_ai_image(
                    prompt=params["prompt"],
                    negative_prompt=params.get("negative_prompt") or "blurry, deformed",
                    model_choice=m_ch,
                    width=gw,
                    height=gh,
                    out_path=src_img,
                )
            clip = animate_image_ken_burns(
                image_path=src_img,
                duration_sec=duration,
                width=width,
                height=height,
                fps=30,
                motion=params.get("motion") or "zoom_in",
                subtitle=subtitle,
                out_path=out_path,
            )
            res = {
                "file_path": str(clip),
                "filename": clip.name,
                "width": width,
                "height": height,
                "duration_sec": duration,
                "model": model_key,
            }

        res["compute_sec"] = round(time.time() - t0, 2)
        res["model_key"] = model_key
        return res


class TTSAdapter(BaseModelAdapter):
    def run(self, model_key: str, params: Dict[str, Any], out_path: Path) -> Dict[str, Any]:
        t0 = time.time()
        eng_map = {
            "edge-tts": "edge",
            "kokoro-onnx": "kokoro",
            "mms-tts-hin": "mms-hin",
        }
        res = synthesize_speech(
            text=params["text"],
            engine=eng_map.get(model_key, "auto"),
            voice=params.get("voice"),
            speed=float(params.get("speed") or 1.0),
            out_path=out_path,
        )
        res["compute_sec"] = round(time.time() - t0, 2)
        res["model_key"] = res.get("engine_used") or model_key
        return res


class MusicAdapter(BaseModelAdapter):
    def run(self, model_key: str, params: Dict[str, Any], out_path: Path) -> Dict[str, Any]:
        t0 = time.time()
        if model_key == "colab-musicgen":
            res = colab_generate_audio(
                "generate_music",
                params["prompt"],
                float(params.get("duration_sec") or 10.0),
                out_path=out_path,
            )
        else:
            res = generate_ai_music(
                prompt=params["prompt"],
                duration_sec=float(params.get("duration_sec") or 10.0),
                out_path=out_path,
            )
        res["compute_sec"] = round(time.time() - t0, 2)
        res["model_key"] = model_key
        return res


class SFXAdapter(BaseModelAdapter):
    def run(self, model_key: str, params: Dict[str, Any], out_path: Path) -> Dict[str, Any]:
        t0 = time.time()
        dur = float(params.get("duration_sec") or 5.0)
        if model_key == "audioldm-sfx":
            res = generate_ai_sfx(
                prompt=params.get("prompt") or params.get("preset") or "natural wind ambience",
                duration_sec=min(10.0, dur),
                num_inference_steps=int(params.get("steps") or 16),
                out_path=out_path,
            )
        else:
            preset = (params.get("preset") or "wind").strip().lower()
            if preset not in DSP_SFX_PRESETS:
                preset = "wind"
            res = generate_dsp_sfx(preset=preset, duration_sec=dur, out_path=out_path)
        res["compute_sec"] = round(time.time() - t0, 2)
        res["model_key"] = model_key
        return res


ADAPTERS: Dict[str, BaseModelAdapter] = {
    "image": ImageAdapter(),
    "storyboard": ImageAdapter(),
    "character_ref": ImageAdapter(),
    "env_ref": ImageAdapter(),
    "video": VideoAdapter(),
    "tts": TTSAdapter(),
    "music": MusicAdapter(),
    "sfx": SFXAdapter(),
    "ambience": SFXAdapter(),
}


def get_adapter(task_type: str) -> BaseModelAdapter:
    adapter = ADAPTERS.get(task_type)
    if adapter is None:
        raise ValueError(f"No adapter registered for task type '{task_type}'.")
    return adapter
