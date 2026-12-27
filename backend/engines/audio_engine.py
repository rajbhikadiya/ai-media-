"""
Zero-credit AI Music, AI Sound Effects (SFX), Procedural DSP SFX, and Audio Mixing Engine.
Runs locally on GTX 1650 (4 GB VRAM) or CPU.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import soundfile as sf

from backend.config import AUDIO_OUT_DIR, get_ffmpeg_path
from backend.engines.gpu_manager import (
    get_safe_diffusers_dtype,
    gpu_slot,
    prepare_diffusers_pipe,
    retry_load,
)


DSP_SFX_PRESETS = [
    "rain",
    "thunder",
    "wind",
    "river",
    "forest_birds",
    "temple_bell",
    "fire_crackle",
    "sci_fi_drone",
    "cinematic_boom",
    "whoosh",
    "heartbeat",
]


def _load_musicgen_small():
    from transformers import AutoProcessor, MusicgenForConditionalGeneration

    device, dtype, _ = get_safe_diffusers_dtype()
    processor = retry_load(lambda: AutoProcessor.from_pretrained("facebook/musicgen-small"))
    model = retry_load(
        lambda: MusicgenForConditionalGeneration.from_pretrained(
            "facebook/musicgen-small",
            torch_dtype=dtype,
        )
    )
    model.to(device)
    model.eval()
    return {"processor": processor, "model": model, "device": device}


def generate_ai_music(
    prompt: str,
    duration_sec: float = 10.0,
    guidance_scale: float = 3.0,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Generate instrumental AI music locally using facebook/musicgen-small."""
    import torch

    prompt = prompt.strip()
    if not prompt:
        raise ValueError("Music prompt cannot be empty.")

    gen_dur = max(3.0, min(float(duration_sec), 28.0))
    max_new_tokens = int(gen_dur * 50)

    if out_path is None:
        out_path = AUDIO_OUT_DIR / f"music_{uuid.uuid4().hex[:10]}.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def _infer(bundle: Dict[str, Any]) -> Dict[str, Any]:
        processor = bundle["processor"]
        model = bundle["model"]
        device = bundle["device"]

        inputs = processor(text=[prompt], padding=True, return_tensors="pt")
        inputs = {k: v.to(device) for k, v in inputs.items()}

        with torch.no_grad():
            audio_values = model.generate(
                **inputs,
                do_sample=True,
                guidance_scale=guidance_scale,
                max_new_tokens=max_new_tokens,
            )

        sr = int(model.config.audio_encoder.sampling_rate)
        wav = audio_values[0, 0].detach().float().cpu().numpy()
        peak = float(np.max(np.abs(wav))) if wav.size else 1.0
        if peak > 0:
            wav = (wav / max(peak, 1e-6)) * 0.92
        sf.write(str(out_path), wav, sr)
        return {
            "file_path": str(out_path),
            "filename": out_path.name,
            "duration_sec": round(len(wav) / sr, 2),
            "sample_rate": sr,
            "model": "facebook/musicgen-small",
            "device": device,
        }

    return gpu_slot.run_locked("musicgen-small", _load_musicgen_small, _infer)


def _load_audioldm_sfx():
    from diffusers import AudioLDMPipeline

    device, dtype, _ = get_safe_diffusers_dtype()
    pipe = retry_load(
        lambda: AudioLDMPipeline.from_pretrained(
            "cvssp/audioldm-s-full-v2",
            torch_dtype=dtype,
        )
    )
    return prepare_diffusers_pipe(pipe, device, upcast_vae=False)


def generate_ai_sfx(
    prompt: str,
    duration_sec: float = 5.0,
    num_inference_steps: int = 20,
    guidance_scale: float = 3.0,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Generate realistic sound effects locally using cvssp/audioldm-s-full-v2."""
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("SFX prompt cannot be empty.")

    dur = max(1.5, min(float(duration_sec), 10.0))
    steps = max(10, min(int(num_inference_steps), 40))

    if out_path is None:
        out_path = AUDIO_OUT_DIR / f"sfx_{uuid.uuid4().hex[:10]}.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def _infer(pipe: Any) -> Dict[str, Any]:
        result = pipe(
            prompt,
            negative_prompt="low quality, distorted noise, speech",
            num_inference_steps=steps,
            audio_length_in_s=dur,
            guidance_scale=guidance_scale,
        )
        audio = np.asarray(result.audios[0], dtype=np.float32)
        sr = 16000
        peak = float(np.max(np.abs(audio))) if audio.size else 1.0
        if peak > 0:
            audio = (audio / max(peak, 1e-6)) * 0.92
        sf.write(str(out_path), audio, sr)
        return {
            "file_path": str(out_path),
            "filename": out_path.name,
            "duration_sec": round(len(audio) / sr, 2),
            "sample_rate": sr,
            "model": "cvssp/audioldm-s-full-v2",
        }

    return gpu_slot.run_locked("audioldm-sfx", _load_audioldm_sfx, _infer)


def generate_dsp_sfx(
    preset: str = "rain",
    duration_sec: float = 8.0,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Instant zero-download procedural DSP sound effect generator.
    Always works offline in milliseconds without GPU.
    """
    sr = 24000
    dur = max(1.0, min(float(duration_sec), 60.0))
    n = int(dur * sr)
    t = np.linspace(0, dur, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(42)
    key = preset.strip().lower()

    if key == "rain":
        noise = rng.normal(0, 1, n).astype(np.float32)
        # Multi-band rain texture
        low = np.convolve(noise, np.ones(18, dtype=np.float32) / 18.0, mode="same")
        mod = 0.7 + 0.3 * np.sin(2 * np.pi * 0.14 * t)
        wav = low * mod * 0.38
        # Subtle droplets
        drops = (rng.random(n) < 0.0012).astype(np.float32)
        wav += np.convolve(drops, np.exp(-np.linspace(0, 8, 220)) * np.sin(2 * np.pi * 1600 * np.linspace(0, 0.01, 220)), mode="same")[:n] * 0.25
    elif key == "thunder":
        noise = rng.normal(0, 1, n).astype(np.float32)
        rumble = np.convolve(noise, np.ones(120, dtype=np.float32) / 120.0, mode="same")
        env = np.exp(-t * 0.65) * (1 - np.exp(-t * 14.0))
        sub = np.sin(2 * np.pi * 46.0 * t) * np.exp(-t * 0.8) * 0.4
        wav = rumble * env * 2.2 + sub
    elif key == "wind":
        noise = rng.normal(0, 1, n).astype(np.float32)
        slow = np.convolve(noise, np.ones(90, dtype=np.float32) / 90.0, mode="same")
        swell = 0.4 + 0.6 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.18 * t))
        wav = slow * swell * 0.65
    elif key == "river":
        noise = rng.normal(0, 1, n).astype(np.float32)
        mid = np.convolve(noise, np.ones(28, dtype=np.float32) / 28.0, mode="same")
        ripples = 0.65 + 0.35 * np.sin(2 * np.pi * 0.35 * t) * np.sin(2 * np.pi * 0.11 * t)
        wav = mid * ripples * 0.45
    elif key == "forest_birds":
        noise = rng.normal(0, 1, n).astype(np.float32)
        breeze = np.convolve(noise, np.ones(110, dtype=np.float32) / 110.0, mode="same") * 0.18
        wav = breeze.copy()
        for start in np.arange(0.3, dur - 0.3, 1.35):
            idx = int(start * sr)
            chirp_len = int(0.18 * sr)
            if idx + chirp_len < n:
                ct = np.linspace(0, 0.18, chirp_len, dtype=np.float32)
                freq = 2400 + 1300 * np.sin(2 * np.pi * 11 * ct)
                env = np.sin(np.pi * ct / 0.18) ** 2
                wav[idx : idx + chirp_len] += 0.25 * env * np.sin(2 * np.pi * freq * ct)
    elif key == "temple_bell":
        wav = np.zeros(n, dtype=np.float32)
        partials = [(220.0, 0.5, 0.55), (440.0, 0.3, 0.9), (663.0, 0.2, 1.3), (885.0, 0.12, 1.8)]
        for strike in np.arange(0.1, dur, 3.5):
            idx = int(strike * sr)
            rem = n - idx
            lt = np.linspace(0, rem / sr, rem, endpoint=False, dtype=np.float32)
            tone = np.zeros(rem, dtype=np.float32)
            for f, amp, dec in partials:
                tone += amp * np.sin(2 * np.pi * f * lt) * np.exp(-lt * dec)
            wav[idx:] += tone * 0.45
    elif key == "fire_crackle":
        noise = rng.normal(0, 1, n).astype(np.float32)
        warm = np.convolve(noise, np.ones(70, dtype=np.float32) / 70.0, mode="same") * 0.22
        pops = (rng.random(n) < 0.0025).astype(np.float32) * rng.uniform(0.3, 1.0, n).astype(np.float32)
        pop_sig = np.convolve(pops, np.exp(-np.linspace(0, 6, 90)), mode="same")[:n] * 0.35
        wav = warm + pop_sig
    elif key == "sci_fi_drone":
        f0 = 65.0
        lfo = 1.0 + 0.015 * np.sin(2 * np.pi * 0.4 * t)
        wav = (
            0.40 * np.sin(2 * np.pi * f0 * lfo * t)
            + 0.25 * np.sin(2 * np.pi * f0 * 1.5 * t)
            + 0.15 * np.sin(2 * np.pi * f0 * 2.02 * t)
        ) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.15 * t))
    elif key == "cinematic_boom":
        freq = 120.0 * np.exp(-t * 1.6) + 34.0
        phase = 2 * np.pi * np.cumsum(freq) / sr
        env = np.exp(-t * 1.1) * (1 - np.exp(-t * 60.0))
        wav = np.sin(phase) * env * 0.85
    elif key == "whoosh":
        noise = rng.normal(0, 1, n).astype(np.float32)
        smooth = np.convolve(noise, np.ones(22, dtype=np.float32) / 22.0, mode="same")
        center = dur * 0.45
        env = np.exp(-((t - center) ** 2) / (2 * (dur * 0.16) ** 2))
        wav = smooth * env * 0.9
    elif key == "heartbeat":
        wav = np.zeros(n, dtype=np.float32)
        for beat in np.arange(0.1, dur, 0.95):
            for offset, amp in ((0.0, 0.75), (0.22, 0.52)):
                idx = int((beat + offset) * sr)
                blen = int(0.18 * sr)
                if idx + blen < n:
                    bt = np.linspace(0, 0.18, blen, dtype=np.float32)
                    wav[idx : idx + blen] += amp * np.sin(2 * np.pi * 55 * bt) * np.exp(-bt * 16.0)
    else:
        raise ValueError(f"Unknown DSP SFX preset: {preset}")

    # Fade edges cleanly
    fade = min(int(0.05 * sr), n // 4)
    if fade > 0:
        wav[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        wav[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)

    peak = float(np.max(np.abs(wav))) if wav.size else 1.0
    if peak > 0:
        wav = np.clip(wav / max(peak, 1e-6) * 0.88, -1.0, 1.0)

    if out_path is None:
        out_path = AUDIO_OUT_DIR / f"dsp_{key}_{uuid.uuid4().hex[:8]}.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), wav, sr)
    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "duration_sec": round(dur, 2),
        "sample_rate": sr,
        "model": f"procedural-dsp:{key}",
    }


def mix_audio_tracks(
    voice_path: Optional[Path] = None,
    music_path: Optional[Path] = None,
    sfx_path: Optional[Path] = None,
    music_volume: float = 0.25,
    sfx_volume: float = 0.35,
    target_duration: Optional[float] = None,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Mix Voice + Music + SFX with FFmpeg.
    Automatically loops music/SFX to match target or voice duration and ducks music when voice is present.
    """
    if not any([voice_path, music_path, sfx_path]):
        raise ValueError("Provide at least one audio track to mix.")

    ffmpeg = get_ffmpeg_path()
    if out_path is None:
        out_path = AUDIO_OUT_DIR / f"mix_{uuid.uuid4().hex[:10]}.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    dur = target_duration
    if dur is None and voice_path and voice_path.exists():
        dur = float(sf.info(str(voice_path)).duration) + 1.5
    if dur is None:
        for p in (music_path, sfx_path):
            if p and p.exists():
                dur = float(sf.info(str(p)).duration)
                break
    dur = max(1.0, float(dur or 10.0))

    inputs: List[str] = []
    filters: List[str] = []
    mix_labels: List[str] = []
    idx = 0

    if voice_path and voice_path.exists():
        inputs.extend(["-i", str(voice_path)])
        filters.append(
            f"[{idx}:a]aresample=24000,aformat=channel_layouts=stereo,apad=whole_dur={dur:.3f}[v]"
        )
        mix_labels.append("[v]")
        idx += 1

    if music_path and music_path.exists():
        inputs.extend(["-stream_loop", "-1", "-i", str(music_path)])
        vol = max(0.0, min(1.5, float(music_volume)))
        filters.append(
            f"[{idx}:a]aresample=24000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},volume={vol:.3f}[m_raw]"
        )
        idx += 1
        if voice_path and voice_path.exists():
            # Split voice as sidechain trigger so music ducks smoothly during speech
            filters.append("[v]asplit=2[v_out][v_sc]")
            filters.append(
                "[m_raw][v_sc]sidechaincompress=threshold=0.03:ratio=4:attack=30:release=350[m_duck]"
            )
            mix_labels = [lbl if lbl != "[v]" else "[v_out]" for lbl in mix_labels]
            mix_labels.append("[m_duck]")
        else:
            mix_labels.append("[m_raw]")

    if sfx_path and sfx_path.exists():
        inputs.extend(["-stream_loop", "-1", "-i", str(sfx_path)])
        svol = max(0.0, min(1.5, float(sfx_volume)))
        filters.append(
            f"[{idx}:a]aresample=24000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},volume={svol:.3f}[s]"
        )
        mix_labels.append("[s]")
        idx += 1

    if len(mix_labels) == 1:
        filters.append(f"{mix_labels[0]}alimiter=limit=0.95[out]")
    else:
        joined = "".join(mix_labels)
        filters.append(
            f"{joined}amix=inputs={len(mix_labels)}:duration=first:normalize=0,alimiter=limit=0.95[out]"
        )

    fade_out_start = max(0.0, dur - 0.8)
    filters.append(f"[out]afade=t=in:st=0:d=0.25,afade=t=out:st={fade_out_start:.3f}:d=0.8[final]")

    cmd = [
        ffmpeg,
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[final]",
        "-t",
        f"{dur:.3f}",
        "-c:a",
        "pcm_s16le",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Audio mix failed: {proc.stderr[-600:]}")

    out_dur = float(sf.info(str(out_path)).duration)
    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "duration_sec": round(out_dur, 2),
    }
