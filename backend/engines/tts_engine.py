"""
Zero-credit Speech / Voiceover (TTS) engine.
Supports:
  1. edge-tts (Free unlimited neural voices: Hindi, English, Indian English, 400+ voices)
  2. kokoro-onnx (100% offline local 82M neural TTS on CPU)
  3. facebook/mms-tts-hin (100% offline Meta VITS Hindi neural TTS)
"""

from __future__ import annotations

import asyncio
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import soundfile as sf

from backend.config import AUDIO_OUT_DIR, MODELS_DIR, get_ffmpeg_path

EDGE_VOICE_PRESETS: List[Dict[str, str]] = [
    {"id": "hi-IN-MadhurNeural", "label": "Hindi Male — Madhur (Edge Neural)", "lang": "hi"},
    {"id": "hi-IN-SwaraNeural", "label": "Hindi Female — Swara (Edge Neural)", "lang": "hi"},
    {"id": "en-IN-PrabhatNeural", "label": "Indian English Male — Prabhat", "lang": "en"},
    {"id": "en-IN-NeerjaNeural", "label": "Indian English Female — Neerja", "lang": "en"},
    {"id": "en-US-AndrewNeural", "label": "US English Male — Andrew", "lang": "en"},
    {"id": "en-US-AriaNeural", "label": "US English Female — Aria", "lang": "en"},
    {"id": "en-GB-RyanNeural", "label": "UK English Male — Ryan", "lang": "en"},
    {"id": "en-GB-SoniaNeural", "label": "UK English Female — Sonia", "lang": "en"},
]

KOKORO_VOICE_PRESETS: List[Dict[str, str]] = [
    {"id": "af_heart", "label": "Kokoro Offline — Heart (Female EN)", "lang": "en"},
    {"id": "af_bella", "label": "Kokoro Offline — Bella (Female EN)", "lang": "en"},
    {"id": "am_adam", "label": "Kokoro Offline — Adam (Male EN)", "lang": "en"},
    {"id": "am_michael", "label": "Kokoro Offline — Michael (Male EN)", "lang": "en"},
    {"id": "bf_emma", "label": "Kokoro Offline — Emma (UK Female)", "lang": "en"},
    {"id": "bm_george", "label": "Kokoro Offline — George (UK Male)", "lang": "en"},
]

KOKORO_MODEL_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
)
KOKORO_VOICES_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
)


def _convert_to_wav_24k(src_path: Path, dst_path: Path) -> None:
    ffmpeg = get_ffmpeg_path()
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(src_path),
        "-ar",
        "24000",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(dst_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg WAV conversion failed: {proc.stderr[-500:]}")


def get_wav_duration(wav_path: Path) -> float:
    info = sf.info(str(wav_path))
    return float(info.duration)


def ensure_kokoro_assets() -> tuple[Path, Path]:
    """Download Kokoro ONNX model & voice pack to D:/AI_Media_Studio/models/kokoro if absent."""
    import shutil
    import httpx

    kokoro_dir = MODELS_DIR / "kokoro"
    kokoro_dir.mkdir(parents=True, exist_ok=True)
    model_path = kokoro_dir / "kokoro-v1.0.onnx"
    voices_path = kokoro_dir / "voices-v1.0.bin"

    for url, target in ((KOKORO_MODEL_URL, model_path), (KOKORO_VOICES_URL, voices_path)):
        if target.exists() and target.stat().st_size > 100_000:
            continue
        tmp = target.with_suffix(".download")
        curl = shutil.which("curl.exe") or shutil.which("curl")
        if curl:
            proc = subprocess.run(
                [curl, "-f", "-L", "-C", "-", "--retry", "8", "--connect-timeout", "15", "-o", str(tmp), url],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0 and tmp.exists() and tmp.stat().st_size > 100_000:
                tmp.replace(target)
                continue
        timeout = httpx.Timeout(connect=15.0, read=45.0, write=30.0, pool=15.0)
        with httpx.Client(follow_redirects=True, timeout=timeout) as client:
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        f.write(chunk)
        tmp.replace(target)

    return model_path, voices_path


def _generate_edge_tts_sync(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_wav: Path,
) -> Path:
    import edge_tts

    tmp_mp3 = out_wav.with_suffix(".mp3")

    async def _run() -> None:
        comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
        await comm.save(str(tmp_mp3))

    asyncio.run(_run())
    _convert_to_wav_24k(tmp_mp3, out_wav)
    tmp_mp3.unlink(missing_ok=True)
    return out_wav


def _generate_kokoro_sync(
    text: str,
    voice: str,
    speed: float,
    out_wav: Path,
) -> Path:
    from kokoro_onnx import Kokoro

    model_path, voices_path = ensure_kokoro_assets()
    kokoro = Kokoro(str(model_path), str(voices_path))
    samples, sample_rate = kokoro.create(text, voice=voice, speed=speed, lang="en-us")
    samples = np.asarray(samples, dtype=np.float32)
    sf.write(str(out_wav), samples, sample_rate)
    if sample_rate != 24000:
        norm_wav = out_wav.with_name(f"{out_wav.stem}_24k.wav")
        _convert_to_wav_24k(out_wav, norm_wav)
        norm_wav.replace(out_wav)
    return out_wav


_mms_hin_cache: Dict[str, Any] = {}


def _generate_mms_hindi_sync(text: str, out_wav: Path) -> Path:
    import torch
    from transformers import AutoTokenizer, VitsModel

    if "model" not in _mms_hin_cache:
        tok = AutoTokenizer.from_pretrained("facebook/mms-tts-hin")
        mdl = VitsModel.from_pretrained("facebook/mms-tts-hin")
        mdl.eval()
        _mms_hin_cache["tokenizer"] = tok
        _mms_hin_cache["model"] = mdl

    tok = _mms_hin_cache["tokenizer"]
    mdl = _mms_hin_cache["model"]

    inputs = tok(text, return_tensors="pt")
    with torch.no_grad():
        output = mdl(**inputs).waveform
    wav_np = output.squeeze().cpu().numpy().astype(np.float32)
    sr = int(getattr(mdl.config, "sampling_rate", 16000))
    raw_wav = out_wav.with_name(f"{out_wav.stem}_raw.wav")
    sf.write(str(raw_wav), wav_np, sr)
    _convert_to_wav_24k(raw_wav, out_wav)
    raw_wav.unlink(missing_ok=True)
    return out_wav


def _contains_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097F" for ch in text)


def synthesize_speech(
    text: str,
    engine: str = "auto",
    voice: Optional[str] = None,
    speed: float = 1.0,
    pitch_hz: int = 0,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Generate speech audio from text with zero paid credits.
    engine: 'auto' | 'edge' | 'kokoro' | 'mms-hin'
    """
    text = text.strip()
    if not text:
        raise ValueError("Text prompt for TTS cannot be empty.")

    if out_path is None:
        out_path = AUDIO_OUT_DIR / f"tts_{uuid.uuid4().hex[:10]}.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    is_hindi = _contains_devanagari(text)
    selected_engine = engine
    if selected_engine == "auto":
        selected_engine = "edge"

    rate_pct = int(round((speed - 1.0) * 100))
    rate_str = f"{rate_pct:+d}%"
    pitch_str = f"{pitch_hz:+d}Hz"

    used_engine = selected_engine
    used_voice = voice

    if selected_engine == "edge":
        used_voice = voice or ("hi-IN-SwaraNeural" if is_hindi else "en-US-AndrewNeural")
        try:
            _generate_edge_tts_sync(text, used_voice, rate_str, pitch_str, out_path)
        except Exception:
            # Automatic offline fallback if no internet / Edge endpoint unreachable
            if is_hindi:
                used_engine = "mms-hin"
                used_voice = "facebook/mms-tts-hin"
                _generate_mms_hindi_sync(text, out_path)
            else:
                used_engine = "kokoro"
                used_voice = "af_heart"
                _generate_kokoro_sync(text, used_voice, speed, out_path)
    elif selected_engine == "kokoro":
        used_voice = voice or "af_heart"
        _generate_kokoro_sync(text, used_voice, speed, out_path)
    elif selected_engine == "mms-hin":
        used_voice = "facebook/mms-tts-hin"
        _generate_mms_hindi_sync(text, out_path)
    else:
        raise ValueError(f"Unsupported TTS engine: {selected_engine}")

    dur = get_wav_duration(out_path)
    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "duration_sec": round(dur, 2),
        "engine_used": used_engine,
        "voice_used": used_voice,
    }


def synthesize_dialogue(
    lines: List[Dict[str, str]],
    engine: str = "auto",
    gap_sec: float = 0.45,
) -> Dict[str, Any]:
    """
    Synthesize multi-line/multi-speaker dialogue into one combined narration track + timeline.
    Each item in `lines`: {"speaker": "...", "text": "...", "voice": "..."}
    """
    if not lines:
        raise ValueError("Dialogue requires at least one line.")

    sr = 24000
    gap_samples = np.zeros(int(gap_sec * sr), dtype=np.float32)
    timeline: List[Dict[str, Any]] = []
    chunks: List[np.ndarray] = []
    cursor = 0.0
    batch_id = uuid.uuid4().hex[:8]

    for idx, line in enumerate(lines):
        txt = (line.get("text") or "").strip()
        if not txt:
            continue
        voice = line.get("voice") or None
        speaker = line.get("speaker") or f"Speaker {idx + 1}"
        line_wav = AUDIO_OUT_DIR / f"dlg_{batch_id}_{idx:02d}.wav"
        res = synthesize_speech(txt, engine=engine, voice=voice, out_path=line_wav)
        data, file_sr = sf.read(str(line_wav), dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        dur = len(data) / float(file_sr)
        timeline.append(
            {
                "index": idx,
                "speaker": speaker,
                "text": txt,
                "start_sec": round(cursor, 3),
                "end_sec": round(cursor + dur, 3),
                "duration_sec": round(dur, 3),
                "voice": res["voice_used"],
                "engine": res["engine_used"],
            }
        )
        chunks.append(data)
        chunks.append(gap_samples)
        cursor += dur + gap_sec

    if not chunks:
        raise ValueError("No valid dialogue lines to synthesize.")

    full_audio = np.concatenate(chunks)
    out_wav = AUDIO_OUT_DIR / f"dialogue_{batch_id}.wav"
    sf.write(str(out_wav), full_audio, sr)
    return {
        "file_path": str(out_wav),
        "filename": out_wav.name,
        "duration_sec": round(len(full_audio) / sr, 2),
        "timeline": timeline,
    }
