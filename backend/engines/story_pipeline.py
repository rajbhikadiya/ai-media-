"""
End-to-End 1-Prompt HD Seamless Cinema Film / Reel Pipeline.
Features:
  - Cohesive visual continuity across scenes (prompt_enhancer)
  - Realistic Vision V5.1 / AnimateDiff-Lightning / SD-Turbo / Colab Wan2.1 & LTX-I2V
  - Multi-track auto-ducked Voice + AI Music + AI/DSP SFX
  - Seamless FFmpeg xfade crossfades + 1080p/720p HD export + Devanagari/English subtitles
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import soundfile as sf

from backend.config import PROJECT_OUT_DIR
from backend.engines.audio_engine import (
    DSP_SFX_PRESETS,
    generate_ai_music,
    generate_ai_sfx,
    generate_dsp_sfx,
    mix_audio_tracks,
)
from backend.engines.colab_client import (
    colab_generate_i2v,
    colab_generate_video,
    get_colab_url,
)
from backend.engines.animator_2d import animate_2d_layered_shot
from backend.engines.image_video_engine import (
    animate_image_ken_burns,
    extract_last_frame,
    fit_clip_to_duration,
    generate_ai_image,
    generate_local_animatediff_video,
    mux_video_and_audio,
)
from backend.engines.prompt_enhancer import STYLE_PROFILES, build_cohesive_scenes, enhance_prompt, is_animation_style
from backend.engines.tts_engine import synthesize_speech


def run_full_production(
    prompt: str,
    scenes: Optional[List[Dict[str, str]]] = None,
    style: str = "cinema",
    tts_engine: str = "auto",
    voice: Optional[str] = None,
    music_prompt: Optional[str] = None,
    sfx_mode: str = "dsp",
    sfx_prompt_or_preset: str = "wind",
    video_backend: str = "local_cinema",
    transition: str = "dissolve",
    transition_dur: float = 0.6,
    width: int = 1280,
    height: int = 720,
    include_subtitles: bool = True,
    progress_cb: Optional[Callable[[str, int], None]] = None,
) -> Dict[str, Any]:
    """
    Produce a seamless HD AI Film / Reel MP4 with unified scene continuity,
    crossfades, synced voiceover, ducked AI music, and SFX.
    """
    def _step(msg: str, pct: int) -> None:
        if progress_cb:
            progress_cb(msg, pct)

    job_id = uuid.uuid4().hex[:8]
    proj_dir = PROJECT_OUT_DIR / f"project_{job_id}"
    proj_dir.mkdir(parents=True, exist_ok=True)

    if scenes:
        prof = STYLE_PROFILES.get(style, STYLE_PROFILES["cinema"])
        scene_list = []
        for sc in scenes:
            raw_vis = (sc.get("visual_prompt") or prompt).strip()
            enh = enhance_prompt(raw_vis, style=style, for_video=True)
            scene_list.append(
                {
                    "narration": sc.get("narration") or "",
                    "visual_prompt": enh["prompt"],
                    "negative_prompt": sc.get("negative_prompt") or enh["negative_prompt"],
                    "duration_sec": sc.get("duration_sec"),
                }
            )
    else:
        scene_list = build_cohesive_scenes(prompt, num_scenes=3, style=style)

    _step(f"Prepared {len(scene_list)} cohesive cinema scenes in {proj_dir.name}", 8)

    # 1. Voiceover per scene
    sr = 24000
    voice_chunks: List[np.ndarray] = []
    scene_durations: List[float] = []
    gap = np.zeros(int(0.4 * sr), dtype=np.float32)

    for idx, sc in enumerate(scene_list):
        narr = (sc.get("narration") or "").strip()
        if narr:
            _step(f"Generating voiceover for scene {idx + 1}/{len(scene_list)}...", 12 + idx * 6)
            v_wav = proj_dir / f"voice_{idx:02d}.wav"
            synthesize_speech(narr, engine=tts_engine, voice=voice, out_path=v_wav)
            data, file_sr = sf.read(str(v_wav), dtype="float32")
            if data.ndim > 1:
                data = data.mean(axis=1)
            dur = max(3.8, (len(data) / float(file_sr)) + 0.6)
            pad_needed = int(round(dur * sr)) - len(data)
            if pad_needed > 0:
                data = np.concatenate([data, np.zeros(pad_needed, dtype=np.float32)])
            voice_chunks.append(data)
            scene_durations.append(dur)
        else:
            dur = float(sc.get("duration_sec") or 4.5)
            voice_chunks.append(np.zeros(int(round(dur * sr)), dtype=np.float32))
            scene_durations.append(dur)
        voice_chunks.append(gap)
        scene_durations[-1] += 0.4

    voice_master: Optional[Path] = None
    if any((sc.get("narration") or "").strip() for sc in scene_list):
        voice_master = proj_dir / "voice_master.wav"
        sf.write(str(voice_master), np.concatenate(voice_chunks), sr)

    total_dur = float(sum(scene_durations))

    # 2. Music generation
    music_path: Optional[Path] = None
    if music_prompt and music_prompt.strip():
        _step("Generating AI background music (MusicGen-Small)...", 34)
        music_path = proj_dir / "music.wav"
        generate_ai_music(
            prompt=music_prompt.strip(),
            duration_sec=min(20.0, max(6.0, total_dur)),
            out_path=music_path,
        )

    # 3. SFX generation
    sfx_path: Optional[Path] = None
    if sfx_mode != "none" and sfx_prompt_or_preset.strip():
        sfx_path = proj_dir / "sfx.wav"
        if sfx_mode == "ai":
            _step("Generating AI sound effect (AudioLDM)...", 46)
            generate_ai_sfx(
                prompt=sfx_prompt_or_preset.strip(),
                duration_sec=min(8.0, total_dur),
                out_path=sfx_path,
            )
        else:
            preset = sfx_prompt_or_preset.strip().lower()
            if preset not in DSP_SFX_PRESETS:
                preset = "wind"
            _step(f"Synthesizing DSP sound effect ({preset})...", 46)
            generate_dsp_sfx(preset=preset, duration_sec=min(20.0, total_dur), out_path=sfx_path)

    # 4. Audio mix
    mixed_audio: Optional[Path] = None
    if any([voice_master, music_path, sfx_path]):
        _step("Mastering multi-track audio with sidechain ducking...", 54)
        mixed_audio = proj_dir / "audio_master.wav"
        mix_audio_tracks(
            voice_path=voice_master,
            music_path=music_path,
            sfx_path=sfx_path,
            target_duration=total_dur,
            out_path=mixed_audio,
        )

    # 5. Visuals per scene (compensate clip length for xfade overlaps so audio stays locked)
    motions = ["zoom_in", "pan_right", "zoom_out", "pan_left"]
    clip_paths: List[Path] = []
    colab_url = get_colab_url()
    use_colab = video_backend in ("colab_gpu", "colab_i2v_chain") or (
        video_backend == "auto" and bool(colab_url)
    )
    use_xfade = transition != "cut" and transition_dur > 0 and len(scene_list) > 1
    fade_pad = float(transition_dur) if use_xfade else 0.0

    # Aspect-aware local generation resolutions
    if width > height:
        fast_w, fast_h = 640, 360
        hd_w, hd_h = 768, 432
        anim_w, anim_h = 512, 288
    elif height > width:
        fast_w, fast_h = 360, 640
        hd_w, hd_h = 432, 768
        anim_w, anim_h = 288, 512
    else:
        fast_w, fast_h = 512, 512
        hd_w, hd_h = 512, 512
        anim_w, anim_h = 384, 384

    prev_end_frame: Optional[Path] = None

    for idx, sc in enumerate(scene_list):
        base_dur = scene_durations[idx]
        # Add fade_pad to every clip except the last so total xfade duration equals total_dur
        clip_dur = base_dur + (fade_pad if idx < len(scene_list) - 1 else 0.0)
        vis_prompt = (sc.get("visual_prompt") or prompt).strip()
        neg_prompt = sc.get("negative_prompt") or "blurry, deformed, watermark, low quality"
        sub_txt = (sc.get("narration") or "").strip() if include_subtitles else None
        pct_base = 58 + int(34 * (idx / max(1, len(scene_list))))
        clip_out = proj_dir / f"scene_{idx:02d}.mp4"

        if use_colab:
            _step(f"Generating scene {idx + 1}/{len(scene_list)} on Free Colab T4 GPU...", pct_base)
            raw_colab = proj_dir / f"colab_raw_{idx:02d}.mp4"
            if video_backend == "colab_i2v_chain" and prev_end_frame is not None:
                colab_generate_i2v(image_path=prev_end_frame, prompt=vis_prompt, out_path=raw_colab)
            else:
                colab_generate_video(prompt=vis_prompt, out_path=raw_colab)
            if video_backend == "colab_i2v_chain":
                prev_end_frame = proj_dir / f"end_frame_{idx:02d}.png"
                extract_last_frame(raw_colab, prev_end_frame)
            fit_clip_to_duration(
                clip_path=raw_colab,
                duration_sec=clip_dur,
                width=width,
                height=height,
                fps=30,
                subtitle=sub_txt,
                out_path=clip_out,
            )
            clip_paths.append(clip_out)

        elif video_backend in ("local_animatediff", "local_animatediff_lightning", "local_animatediff_anime"):
            _step(
                f"Generating scene {idx + 1}/{len(scene_list)} AI Diffusion Animation (8-Step Lightning HD)...",
                pct_base,
            )
            raw_anim = proj_dir / f"anim_raw_{idx:02d}.mp4"
            variant = "classic" if video_backend == "local_animatediff" else "lightning"
            effective_style = "anime" if video_backend == "local_animatediff_anime" and not is_animation_style(style) else style
            generate_local_animatediff_video(
                prompt=vis_prompt,
                negative_prompt=neg_prompt,
                variant=variant,
                base_style=effective_style,
                motion=motions[idx % len(motions)],
                seamless_loop=True,
                num_frames=16,
                width=anim_w,
                height=anim_h,
                target_width=width,
                target_height=height,
                smooth_to_24fps=True,
                out_path=raw_anim,
            )
            fit_clip_to_duration(
                clip_path=raw_anim,
                duration_sec=clip_dur,
                width=width,
                height=height,
                fps=30,
                subtitle=sub_txt,
                out_path=clip_out,
            )
            clip_paths.append(clip_out)

        elif video_backend == "local_cartoon_2d":
            _step(f"Rendering 2D layered cel animation scene {idx + 1}/{len(scene_list)}...", pct_base)
            bg_out = proj_dir / f"bg2d_{idx:02d}.png"
            m_choice = "mistoon-anime" if is_animation_style(style) else "sd-turbo"
            generate_ai_image(
                prompt=vis_prompt,
                negative_prompt=neg_prompt,
                model_choice=m_choice,
                width=hd_w,
                height=hd_h,
                steps=20 if m_choice == "mistoon-anime" else 4,
                out_path=bg_out,
            )
            v_wav = proj_dir / f"voice_{idx:02d}.wav"
            animate_2d_layered_shot(
                background_path=bg_out,
                voice_path=v_wav if v_wav.exists() else None,
                duration_sec=clip_dur,
                width=width,
                height=height,
                fps=24,
                motion=motions[idx % len(motions)],
                style=style,
                subtitle=sub_txt,
                out_path=clip_out,
            )
            clip_paths.append(clip_out)

        elif video_backend == "local_storyboard":
            # Fast SD-Turbo mode
            _step(f"Generating scene {idx + 1}/{len(scene_list)} (Fast SD-Turbo + HD Motion)...", pct_base)
            img_out = proj_dir / f"scene_{idx:02d}.png"
            generate_ai_image(
                prompt=vis_prompt,
                model_choice="sd-turbo",
                width=fast_w,
                height=fast_h,
                steps=4,
                out_path=img_out,
            )
            animate_image_ken_burns(
                image_path=img_out,
                duration_sec=clip_dur,
                width=width,
                height=height,
                fps=30,
                motion=motions[idx % len(motions)],
                subtitle=sub_txt,
                out_path=clip_out,
            )
            clip_paths.append(clip_out)

        else:
            # Style-aware HD Keyframe: MistoonAnime V2 for anime/cartoons, Realistic Vision V5.1 for cinema
            use_anime_ckpt = is_animation_style(style)
            m_choice = "mistoon-anime" if use_anime_ckpt else "realistic"
            _step(
                f"Generating scene {idx + 1}/{len(scene_list)} ({'MistoonAnime V2' if use_anime_ckpt else 'Realistic Vision V5.1'} HD)...",
                pct_base,
            )
            img_out = proj_dir / f"scene_{idx:02d}.png"
            generate_ai_image(
                prompt=vis_prompt,
                negative_prompt=neg_prompt,
                model_choice=m_choice,
                width=hd_w,
                height=hd_h,
                steps=20,
                out_path=img_out,
            )
            animate_image_ken_burns(
                image_path=img_out,
                duration_sec=clip_dur,
                width=width,
                height=height,
                fps=30,
                motion=motions[idx % len(motions)],
                subtitle=sub_txt,
                out_path=clip_out,
            )
            clip_paths.append(clip_out)

    # 6. Seamless xfade assembly
    _step(f"Rendering seamless {width}x{height} HD MP4 film...", 94)
    final_mp4 = proj_dir / f"ai_studio_film_{job_id}.mp4"
    res = mux_video_and_audio(
        clip_paths=clip_paths,
        audio_path=mixed_audio,
        width=width,
        height=height,
        fps=30,
        transition=transition,
        transition_dur=transition_dur,
        out_path=final_mp4,
    )
    _step("Completed!", 100)
    return {
        **res,
        "project_dir": str(proj_dir),
        "duration_sec": round(total_dur, 2),
        "scenes_count": len(scene_list),
        "audio_file": str(mixed_audio) if mixed_audio else None,
        "video_backend": "colab_gpu" if use_colab else video_backend,
    }
