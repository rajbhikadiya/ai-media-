"""Tests for anime & cartoon prompt engineering, Director character/model routing, and 2D layered animation."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw

from backend.agents.director import create_and_plan_project
from backend.agents.quality_control import inspect_video
from backend.core.model_router import select_model
from backend.database.db import init_db
from backend.database.repositories import list_characters, list_tasks
from backend.engines.animator_2d import animate_2d_layered_shot
from backend.engines.prompt_enhancer import STYLE_PROFILES, enhance_prompt


def test_prompt_enhancer_animation_style_budget_and_negative() -> None:
    long_story = ", ".join(
        [
            "Young cheerful spiky-haired boy hero wearing a bright red jacket",
            "standing beside a friendly little metal robot on a sunny cobbled street",
            "cherry blossom petals drifting in the breeze",
            "vibrant rooftops in the distance",
            "warm morning sunlight streaming over lantern posts",
            "dynamic action pose ready for adventure",
        ]
    )
    res_anime = enhance_prompt(long_story, style="anime", for_video=True, motion_intensity="high")
    assert res_anime["prompt"].startswith(STYLE_PROFILES["anime"]["prefix"])
    assert "photorealistic" not in res_anime["prompt"].lower()
    assert "photorealistic" in res_anime["negative_prompt"].lower()
    assert len(res_anime["prompt"]) <= 345

    res_cartoon = enhance_prompt(long_story, style="cartoon", for_video=True, motion_intensity="medium")
    assert res_cartoon["prompt"].startswith(STYLE_PROFILES["cartoon"]["prefix"])
    assert "35mm photograph" not in res_cartoon["prompt"].lower()
    assert "photorealistic" in res_cartoon["negative_prompt"].lower()


def test_director_extracts_stylized_characters_and_routes_animation(tmp_path: Path) -> None:
    db = tmp_path / "anim_dir.db"
    init_db(db)

    proj = create_and_plan_project(
        {
            "title": "Bolt & Whiskers",
            "brief": "Bolt the tiny robot and playful silver cat explore a glowing cherry blossom village.",
            "script_text": "Bolt the blue robot waves cheerfully at a curious silver cat beside a wooden pagoda.",
            "style": "anime",
            "video_backend": "local_cartoon_2d",
            "target_duration_sec": 12.0,
            "sfx_mode": "none",
            "music_prompt": "",
        },
        db_path=db,
    )
    chars = list_characters(proj["id"], db_path=db)
    assert len(chars) >= 1
    combined_looks = " ".join(f"{c['appearance']} {c['clothing']}" for c in chars).lower()
    assert "weathered dark wool coat" not in combined_looks

    tasks = list_tasks(proj["id"], db_path=db)
    sb_tasks = [t for t in tasks if t["stage"] in ("character_ref", "storyboard")]
    assert sb_tasks and all(t["payload"].get("preferred_model") == "mistoon-anime" for t in sb_tasks)

    vid_tasks = [t for t in tasks if t["stage"] == "video"]
    assert vid_tasks and all(t["payload"].get("preferred_model") == "cartoon-2d-animator" for t in vid_tasks)

    cpu_only_hw = {"gpu": {"cuda_available": False, "total_vram_mb": 0}, "ram_total_gb": 16.0, "colab": {"connected": False}}
    assert select_model("video", style="cartoon", hardware_override=cpu_only_hw, allow_colab=False)["selected_model"] == "cartoon-2d-animator"
    assert select_model("video", style="cinema", hardware_override=cpu_only_hw, allow_colab=False)["selected_model"] == "ffmpeg-kenburns-fallback"


def test_animate_2d_layered_shot_renders_valid_mp4(tmp_path: Path) -> None:
    env_png = tmp_path / "env.png"
    arr = np.zeros((432, 768, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(70, 210, 768, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(120, 225, 432, dtype=np.uint8)[:, None]
    arr[:, :, 2] = 235
    Image.fromarray(arr).save(env_png)

    char_png = tmp_path / "char.png"
    char_img = Image.new("RGB", (512, 512), (255, 255, 255))
    draw = ImageDraw.Draw(char_img)
    draw.rounded_rectangle((170, 140, 340, 420), radius=34, fill=(45, 130, 235), outline=(20, 28, 45), width=6)
    draw.ellipse((195, 70, 315, 180), fill=(255, 214, 175), outline=(20, 28, 45), width=5)
    draw.ellipse((225, 110, 245, 135), fill=(20, 25, 40))
    draw.ellipse((268, 110, 288, 135), fill=(20, 25, 40))
    char_img.save(char_png)

    sr = 24000
    t = np.linspace(0, 2.0, sr * 2, endpoint=False, dtype=np.float32)
    wav = (0.35 * np.sin(2 * np.pi * 320 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 4.5 * t))).astype(np.float32)
    wav_path = tmp_path / "voice.wav"
    sf.write(str(wav_path), wav, sr)

    out_mp4 = tmp_path / "shot_2d.mp4"
    res = animate_2d_layered_shot(
        background_path=env_png,
        character_path=char_png,
        voice_path=wav_path,
        duration_sec=2.0,
        width=1280,
        height=720,
        fps=24,
        motion="zoom_in",
        style="cartoon",
        subtitle="Ready for adventure!",
        out_path=out_mp4,
    )
    assert Path(res["file_path"]).exists()

    qc = inspect_video(out_mp4, expected_w=1280, expected_h=720, min_duration_sec=1.5)
    assert qc["status"] in ("PASS", "REVIEW"), f"Unexpected QC failure: {qc}"
    assert qc["issues"] == []
    assert qc["metrics"]["fps"] >= 24.0
    assert qc["metrics"]["width"] == 1280
    assert qc["metrics"]["height"] == 720
