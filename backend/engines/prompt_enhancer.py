"""
Style-Aware Animation & Cinema Prompt Engine.
Keeps style cues inside CLIP's 77-token budget, blocks photorealistic bias when rendering
anime/cartoons, and enriches short prompts into dynamic shot sequences with motion beats.
"""

from __future__ import annotations

import re
from typing import Dict, List

ANIMATION_STYLES = {"anime", "ghibli", "cartoon", "pixar_3d"}

STYLE_PROFILES: Dict[str, Dict[str, str]] = {
    "anime": {
        "label": "2D Anime Series (Shonen / Cel-Shaded)",
        "prefix": "anime keyframe, masterpiece cel-shaded 2d animation, crisp ink lineart, expressive face, vivid anime colors",
        "suffix": "dynamic anime lighting, painted scenery, studio quality animation frame",
        "negative": (
            "photorealistic, real photo, live action, 35mm photograph, skin pores, 3d cgi render, "
            "western cartoon, blurry, flicker, morphing, extra fingers, deformed anatomy, watermark, text, lowres"
        ),
    },
    "ghibli": {
        "label": "Ghibli Hand-Painted Anime Film",
        "prefix": "hand-painted anime film frame, studio ghibli aesthetic, warm watercolor gouache sky, expressive character",
        "suffix": "lush scenic backdrop, soft sunlit atmosphere, storybook animation art",
        "negative": (
            "photorealistic, photograph, dark gritty realism, neon cyberpunk, 3d plastic render, "
            "blurry, deformed, extra limbs, watermark, text, lowres"
        ),
    },
    "cartoon": {
        "label": "Classic 2D Cartoon (Bold Toon / Kids)",
        "prefix": "2d cartoon animation frame, clean bold dark outlines, vibrant flat cel shading, playful expressive pose",
        "suffix": "saturday morning cartoon background art, exaggerated lively acting, saturated colors",
        "negative": (
            "photorealistic, real photo, 35mm film, realistic skin texture, scary, uncanny 3d, "
            "blurry, messy sketch, deformed, extra limbs, watermark, text"
        ),
    },
    "pixar_3d": {
        "label": "Stylized 3D Cartoon Film (Pixar-Style)",
        "prefix": "3d animated feature film frame, stylized big-eyed cartoon character, soft global illumination",
        "suffix": "vibrant theatrical rim light, polished stylized textures, expressive charm",
        "negative": (
            "2d flat sketch, gritty live action photo, uncanny valley, plastic artifacts, "
            "blurry, deformed, watermark, text, lowres"
        ),
    },
    "cinema": {
        "label": "Photorealistic Cinema (Veo-Style)",
        "prefix": "cinematic 35mm film still",
        "suffix": "photorealistic, volumetric light, realistic textures, filmic color grade",
        "negative": (
            "cartoon, anime, illustration, 3d render, plastic skin, blurry, flicker, morphing, "
            "deformed, extra limbs, watermark, text, oversaturated, lowres"
        ),
    },
    "documentary": {
        "label": "National Geographic / Documentary",
        "prefix": "authentic documentary photograph",
        "suffix": "natural daylight, crisp optical clarity, real life textures",
        "negative": "anime, cartoon, painting, illustration, cgi, blurry, artifacts, watermark, text, deformed",
    },
    "mythology": {
        "label": "Epic Historical / Spiritual",
        "prefix": "epic historical cinema frame",
        "suffix": "golden atmospheric haze, rich architectural detail, dramatic rim light",
        "negative": "modern clothing, plastic, cartoon, blurry, deformed hands, extra fingers, watermark, text",
    },
    "scifi": {
        "label": "Realistic Sci-Fi / Futuristic",
        "prefix": "photorealistic sci-fi cinematography",
        "suffix": "volumetric fog, anamorphic lens, moody filmic grade",
        "negative": "lowpoly, cartoon, flat lighting, blurry, noisy, watermark, text, deformed",
    },
    "none": {
        "label": "Raw Prompt (No Enhancement)",
        "prefix": "",
        "suffix": "",
        "negative": "blurry, deformed, watermark, low quality",
    },
}


def is_animation_style(style: str) -> bool:
    return (style or "").strip().lower() in ANIMATION_STYLES


def _compact_for_clip(text: str, max_chars: int = 260) -> str:
    """Keep the most informative tokens under ~65-75 CLIP tokens without losing style/subject."""
    cleaned = re.sub(r"\s+", " ", text).strip(" ,.")
    if len(cleaned) <= max_chars:
        return cleaned
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    kept: List[str] = []
    cur_len = 0
    for part in parts:
        extra = len(part) + (2 if kept else 0)
        if cur_len + extra > max_chars and kept:
            continue
        kept.append(part)
        cur_len += extra
    if not kept:
        return cleaned[:max_chars].rsplit(" ", 1)[0]
    return ", ".join(kept)


def enhance_prompt(
    prompt: str,
    style: str = "cinema",
    for_video: bool = True,
    motion_intensity: str = "medium",
) -> Dict[str, str]:
    """
    Build a CLIP-budget-friendly prompt with style FIRST so AnimateDiff / SD1.5
    never loses anime/cartoon stylization after 77 tokens.
    """
    clean = re.sub(r"\s+", " ", prompt.strip())
    prof = STYLE_PROFILES.get((style or "cinema").strip().lower(), STYLE_PROFILES["cinema"])
    prefix = prof["prefix"]
    suffix = prof["suffix"]
    if not prefix and not suffix:
        return {"prompt": clean, "negative_prompt": prof["negative"]}

    motion_cue = ""
    if for_video:
        if is_animation_style(style):
            motion_cue = {
                "low": "gentle blinking, soft wind blowing hair and clothes, subtle sway",
                "high": "energetic dynamic action movement, flowing hair and fabric, expressive gesture, fast camera pan",
            }.get(motion_intensity, "lively natural character motion, blinking eyes, wind in hair, smooth camera motion")
        else:
            motion_cue = {
                "low": "subtle breathing, gentle atmospheric drift",
                "high": "dynamic tracking camera movement, energetic motion, sweeping perspective",
            }.get(motion_intensity, "fluid natural motion, gentle continuous camera drift")

    # Put style prefix + user subject FIRST, then motion & suffix, compacting politely for CLIP 77-token budget
    core = _compact_for_clip(clean, max_chars=240 if for_video else 250)
    pieces = [p for p in (prefix, core, motion_cue, suffix) if p]
    enhanced = _compact_for_clip(", ".join(pieces), max_chars=340)
    return {"prompt": enhanced, "negative_prompt": prof["negative"]}


def build_cohesive_scenes(topic: str, num_scenes: int = 3, style: str = "cinema") -> List[Dict[str, str]]:
    """
    Split a story/topic into visually continuous scenes with distinct action/camera beats
    so multi-scene animations show clear story progression rather than static repetition.
    """
    clean = topic.strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", clean) if s.strip()]
    prof = STYLE_PROFILES.get((style or "cinema").strip().lower(), STYLE_PROFILES["cinema"])

    core_anchor = sentences[0] if sentences else clean
    if len(core_anchor) > 85:
        core_anchor = core_anchor[:85].rsplit(" ", 1)[0]

    if is_animation_style(style):
        beats = [
            ("wide establishing shot, character entering frame dynamically", "medium"),
            ("dynamic medium action shot, expressive gesture and motion lines", "high"),
            ("expressive close-up reaction shot, wind blowing hair, glowing eyes", "medium"),
            ("scenic pull-back finale shot, sweeping sky and atmosphere", "low"),
        ]
    else:
        beats = [
            ("wide establishing tracking shot, sweeping perspective, atmospheric depth", "medium"),
            ("smooth medium push-in shot, rich subject action and foreground depth", "high"),
            ("dramatic close cinematic angle, golden rim lighting, shallow depth of field", "medium"),
            ("gentle pull-back reveal shot, expansive horizon, serene atmosphere", "low"),
        ]

    scenes: List[Dict[str, str]] = []
    if len(sentences) >= 2:
        chosen = sentences[: max(2, min(num_scenes, 6))]
        for idx, sent in enumerate(chosen):
            beat_txt, m_int = beats[idx % len(beats)]
            raw_vis = f"{sent}, setting ({core_anchor}), {beat_txt}"
            enh = enhance_prompt(raw_vis, style=style, for_video=True, motion_intensity=m_int)
            scenes.append(
                {
                    "narration": sent,
                    "visual_prompt": enh["prompt"],
                    "negative_prompt": enh["negative_prompt"],
                }
            )
        return scenes

    n = max(2, min(num_scenes, 5))
    for idx in range(n):
        beat_txt, m_int = beats[idx % len(beats)]
        raw_vis = f"{clean}, {beat_txt}"
        enh = enhance_prompt(raw_vis, style=style, for_video=True, motion_intensity=m_int)
        scenes.append(
            {
                "narration": clean if idx == 0 else "",
                "visual_prompt": enh["prompt"],
                "negative_prompt": enh["negative_prompt"],
            }
        )
    return scenes
