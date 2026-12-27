"""Acceptance tests for Model Router feasibility, license tracking, and Quality Control."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import soundfile as sf
from PIL import Image

from backend.agents.quality_control import inspect_audio, inspect_image
from backend.core.model_registry import is_model_installed
from backend.core.model_router import select_model


def test_model_router_hardware_and_license_rules() -> None:
    cpu_only_hw = {
        "gpu": {"cuda_available": False, "total_vram_mb": 0},
        "ram_total_gb": 16.0,
        "colab": {"connected": False},
    }
    # When GPU is unavailable and Colab is offline, video must fall back cleanly to local CPU ffmpeg
    r_vid = select_model("video", hardware_override=cpu_only_hw, allow_colab=False)
    assert r_vid["selected_model"] == "ffmpeg-kenburns-fallback"
    assert r_vid["target_worker"] == "local_cpu"

    # Commercial-safe filter excludes CC-BY-NC musicgen-small
    r_music_comm = select_model("music", require_commercial_safe=True)
    assert r_music_comm["selected_model"] is None

    # Commercial-safe SFX picks built-in MIT DSP SFX instead of CC-BY-NC AudioLDM
    r_sfx_comm = select_model("sfx", require_commercial_safe=True)
    assert r_sfx_comm["selected_model"] == "dsp-sfx"
    assert r_sfx_comm["commercial_safe"] is True


def test_real_model_weight_verification() -> None:
    # Partial snapshot without UNet/VAE must report False
    assert is_model_installed("sd15-dreamshaper") is False
    # Verified installed models must report True
    for key in ("sd-turbo", "realistic-vision-v51", "animatediff-lightning", "musicgen-small", "audioldm-sfx", "kokoro-onnx", "mms-tts-hin"):
        assert is_model_installed(key) is True, f"Expected {key} to be verified installed"


def test_quality_control_detects_black_images_silence_and_clipping(tmp_path: Path) -> None:
    black_png = tmp_path / "black.png"
    Image.new("RGB", (512, 512), (0, 0, 0)).save(black_png)
    qc_black = inspect_image(black_png)
    assert qc_black["status"] == "FAIL"

    good_png = tmp_path / "good.png"
    arr = np.zeros((512, 512, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(20, 220, 512, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(30, 210, 512, dtype=np.uint8)[:, None]
    arr[:, :, 2] = 120
    Image.fromarray(arr).save(good_png)
    qc_good = inspect_image(good_png, expected_w=512, expected_h=512)
    assert qc_good["status"] in ("PASS", "REVIEW")
    assert qc_good["issues"] == []

    sr = 24000
    silent_wav = tmp_path / "silent.wav"
    sf.write(str(silent_wav), np.zeros(sr * 2, dtype=np.float32), sr)
    assert inspect_audio(silent_wav)["status"] == "FAIL"

    clipped_wav = tmp_path / "clipped.wav"
    sf.write(str(clipped_wav), np.ones(sr * 2, dtype=np.float32), sr)
    assert inspect_audio(clipped_wav)["status"] == "FAIL"

    t = np.linspace(0, 2.0, sr * 2, endpoint=False, dtype=np.float32)
    tone_wav = tmp_path / "tone.wav"
    sf.write(str(tone_wav), 0.35 * np.sin(2 * np.pi * 440 * t), sr)
    qc_tone = inspect_audio(tone_wav)
    assert qc_tone["status"] == "PASS"
