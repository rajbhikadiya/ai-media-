"""
Cinema Prompt & Scene Continuity Enhancer.
Transforms short plain prompts into cohesive, photorealistic, cinematic descriptions
so multi-scene AI videos maintain consistent lighting, color grading, and realism.
"""

from __future__ import annotations

import re
from typing import Dict, List


STYLE_PROFILES: Dict[str, Dict[str, str]] = {
    "cinema": {
        "label": "Photorealistic Cinema (Veo-Style)",
        "suffix": "photorealistic 35mm cinema film, volumetric light, realistic textures, filmic color grade",
        "negative": (
            "cartoon, cgi, 3d render, plastic skin, blurry, flicker, morphing, "
            "deformed, extra limbs, watermark, text, oversaturated, lowres"
        ),
    },
    "documentary": {
        "label": "National Geographic / Documentary",
        "suffix": "authentic documentary photography, natural daylight, crisp optical clarity, real textures",
        "negative": "anime, painting, illustration, cgi, blurry, artifacts, watermark, text, deformed",
    },
    "mythology": {
        "label": "Epic Historical / Spiritual",
        "suffix": "epic historical realism, golden atmospheric haze, rich architectural detail, dramatic rim light",
        "negative": "modern clothing, plastic, cartoon, blurry, deformed hands, extra fingers, watermark, text",
    },
    "scifi": {
        "label": "Realistic Sci-Fi / Futuristic",
        "suffix": "photorealistic sci-fi cinematography, volumetric fog, anamorphic lens, moody filmic grade",
        "negative": "lowpoly, cartoon, flat lighting, blurry, noisy, watermark, text, deformed",
    },
    "anime": {
        "label": "High-Budget Anime Film",
        "suffix": "theatrical anime film frame, detailed hand-painted background, radiant sky light, crisp linework",
        "negative": "blurry, sketch, ugly, deformed, watermark, text, low quality",
    },
    "none": {
        "label": "Raw Prompt (No Enhancement)",
        "suffix": "",
        "negative": "blurry, deformed, watermark, low quality",
    },
}


def enhance_prompt(prompt: str, style: str = "cinema", for_video: bool = True) -> Dict[str, str]:
    """Return enriched cinema prompt + tailored negative prompt."""
    clean = prompt.strip()
    prof = STYLE_PROFILES.get(style, STYLE_PROFILES["cinema"])
    suffix = prof["suffix"]
    if not suffix:
        return {"prompt": clean, "negative_prompt": prof["negative"]}

    motion_cue = (
        "fluid natural motion, gentle continuous camera drift, coherent frames, "
        if for_video
        else ""
    )
    if len(clean) > 220:
        # Keep short so CLIP 77-token budget focuses on user subject first
        enhanced = f"{clean}, {motion_cue}photorealistic cinema film, crisp 35mm detail"
    else:
        enhanced = f"{clean}, {motion_cue}{suffix}"

    return {"prompt": enhanced, "negative_prompt": prof["negative"]}


def build_cohesive_scenes(topic: str, num_scenes: int = 3, style: str = "cinema") -> List[Dict[str, str]]:
    """
    Split a story/topic into visually continuous scenes sharing a unified look,
    lighting mood, and camera progression so crossfades feel like one continuous film.
    """
    clean = topic.strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", clean) if s.strip()]
    prof = STYLE_PROFILES.get(style, STYLE_PROFILES["cinema"])

    # Shared anchor derived from core subject so scenes don't drift into unrelated styles
    core_anchor = sentences[0] if sentences else clean
    if len(core_anchor) > 100:
        core_anchor = core_anchor[:100].rsplit(" ", 1)[0]

    camera_beats = [
        "wide establishing tracking shot, sweeping perspective, atmospheric depth",
        "smooth medium push-in shot, rich foreground and subject detail, natural motion",
        "dramatic close cinematic angle, golden rim lighting, shallow depth of field",
        "gentle pull-back reveal shot, expansive horizon, serene lingering atmosphere",
    ]

    scenes: List[Dict[str, str]] = []
    if len(sentences) >= 2:
        chosen = sentences[: max(2, min(num_scenes, 6))]
        for idx, sent in enumerate(chosen):
            beat = camera_beats[idx % len(camera_beats)]
            vis = f"{sent}, visual continuity with ({core_anchor}), {beat}, {prof['suffix']}".strip(", ")
            scenes.append(
                {
                    "narration": sent,
                    "visual_prompt": vis,
                    "negative_prompt": prof["negative"],
                }
            )
        return scenes

    n = max(2, min(num_scenes, 5))
    for idx in range(n):
        beat = camera_beats[idx % len(camera_beats)]
        vis = f"{clean}, {beat}, {prof['suffix']}".strip(", ")
        scenes.append(
            {
                "narration": clean if idx == 0 else "",
                "visual_prompt": vis,
                "negative_prompt": prof["negative"],
            }
        )
    return scenes
