"""
AI Director, Script-to-Shots Engine, and Character/Environment Bible Continuity Builder.
Converts a brief or screenplay into structured characters, environments, scenes, shots,
and resumable tasks without overwriting existing user story meaning.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.database.repositories import (
    create_character,
    create_environment,
    create_project,
    create_scene,
    create_shot,
    create_task,
    list_characters,
    list_environments,
    list_shots,
    update_project,
    update_shot,
)
from backend.engines.prompt_enhancer import STYLE_PROFILES, enhance_prompt, is_animation_style

_DEFAULT_CHAR_VOICES_EN = ["en-US-AndrewNeural", "en-US-AriaNeural", "en-GB-RyanNeural", "en-GB-SoniaNeural"]
_DEFAULT_CHAR_VOICES_HI = ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "en-IN-PrabhatNeural", "en-IN-NeerjaNeural"]
_DEFAULT_KOKORO_VOICES = ["am_adam", "af_heart", "bm_george", "bf_emma"]

_FRAMING_CYCLE = [
    "wide establishing shot",
    "medium two-shot",
    "over-the-shoulder close-up",
    "medium reaction close-up",
    "wide pull-back shot",
]
_MOTION_CYCLE = ["zoom_in", "pan_right", "zoom_out", "pan_left"]


def _contains_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097F" for ch in text)


def _infer_character_look(name: str, context: str, idx: int, style: str = "cinema") -> Dict[str, str]:
    lower = f"{name} {context}".lower()
    is_anim = is_animation_style(style)
    if any(w in lower for w in ("sage", "rishi", "dadaji", "grandfather", "elder", "monk")):
        return {
            "role": "elder / mentor",
            "appearance": f"{name}, wise elderly man with silver-white beard, calm expressive eyes",
            "clothing": "flowing ivory and saffron cotton shawl over traditional dhoti",
            "distinguishing_features": "wooden rudraksha mala beads, gentle posture",
        }
    if any(w in lower for w in ("robot", "mecha", "bot", "android")):
        return {
            "role": "robot companion",
            "appearance": f"{name}, charming expressive rounded robot with glowing cyan visor eyes",
            "clothing": "sleek painted cobalt and white articulated armor plating",
            "distinguishing_features": "floating antenna light and cheerful metallic joints",
        }
    if any(w in lower for w in ("cat", "kitten", "neko", "tom")):
        return {
            "role": "feline character",
            "appearance": f"{name}, expressive stylized cat with big bright eyes, twitching whiskers, sleek fur",
            "clothing": "playful agile silhouette with striped tail",
            "distinguishing_features": "exaggerated comical cartoon ears and lively paws",
        }
    if any(w in lower for w in ("mouse", "jerry", "fox", "kitsune", "rabbit", "bunny")):
        species = "clever tiny mouse" if any(w in lower for w in ("mouse", "jerry")) else ("agile amber fox" if "fox" in lower or "kitsune" in lower else "lively cartoon rabbit")
        return {
            "role": "nimble trickster",
            "appearance": f"{name}, {species} with oversized expressive ears and bright sparkling eyes",
            "clothing": "sleek colorful fur patterns and agile stance",
            "distinguishing_features": "mischievous energetic grin",
        }
    if any(w in lower for w in ("ninja", "shinobi", "samurai", "swordsman", "warrior")):
        return {
            "role": "anime warrior",
            "appearance": f"{name}, determined young anime warrior with spiky dark hair and sharp glowing eyes",
            "clothing": "stylized indigo combat tunic with flowing crimson scarf",
            "distinguishing_features": "windswept dynamic hair and katana hilt at waist",
        }
    if any(w in lower for w in ("wizard", "witch", "mage", "sorcerer")):
        return {
            "role": "arcane mage",
            "appearance": f"{name}, spirited young mage with luminous starry eyes and windblown hair",
            "clothing": "emerald wizard cloak trimmed with golden trim and wide pointed hat",
            "distinguishing_features": "glowing crystal-tipped wooden staff",
        }
    if any(w in lower for w in ("aarav", "boy", "kai", "child", "student", "young", "kid")):
        return {
            "role": "young protagonist",
            "appearance": f"{name}, curious young boy with dark tousled hair, bright attentive eyes",
            "clothing": "vibrant indigo anime hoodie and scarf" if is_anim else "simple earth-toned linen kurta and vest",
            "distinguishing_features": "expressive animated silhouette" if is_anim else "expressive face lit by firelight",
        }
    if any(w in lower for w in ("woman", "girl", "maya", "aria", "yuki", "sakura", "queen", "princess", "devi")):
        return {
            "role": "lead character",
            "appearance": f"{name}, expressive young woman with flowing dark hair and warm eyes",
            "clothing": "vibrant emerald and cream flowing jacket" if is_anim else "deep emerald embroidered cloak over handwoven dress",
            "distinguishing_features": "golden hair ribbon" if is_anim else "brass pendant necklace",
        }
    if is_anim:
        anim_presets = [
            ("hero protagonist", f"{name}, expressive stylized anime protagonist with bright eyes and tousled hair", "crisp cobalt jacket with flowing crimson scarf", "lively dynamic pose"),
            ("companion", f"{name}, cheerful stylized cartoon companion with large expressive eyes", "sunny yellow hoodie and backpack", "bright expressive smile"),
        ]
        role, app, cloth, feat = anim_presets[idx % len(anim_presets)]
        return {"role": role, "appearance": app, "clothing": cloth, "distinguishing_features": feat}
    presets = [
        ("lead character", f"{name}, expressive adult traveler in late 20s with sharp features", "weathered dark wool coat and scarf", "leather satchel"),
        ("companion", f"{name}, thoughtful companion in early 30s with warm eyes", "olive utility jacket over textured shirt", "brass compass"),
    ]
    role, app, cloth, feat = presets[idx % len(presets)]
    return {"role": role, "appearance": app, "clothing": cloth, "distinguishing_features": feat}


def _extract_prose_characters(raw_text: str) -> List[str]:
    """Detect named characters or clear animal/character archetypes from plain prose briefs."""
    stop = {
        "Scene", "The", "At", "In", "On", "A", "An", "Once", "Long", "And", "When", "After",
        "Tokyo", "Himalayas", "Sindhu", "Ghibli", "Anime", "Cartoon", "Pixar", "Sunday",
    }
    found: List[str] = []
    for tok in re.findall(r"\b[A-Z][a-z]{2,14}\b", raw_text):
        if tok not in stop and tok not in found:
            found.append(tok)
    if found:
        return found[:2]
    lower = raw_text.lower()
    for noun, label in [
        ("robot", "Robo"), ("cat", "Neko"), ("fox", "Kitsune"), ("dragon", "Ryuu"),
        ("ninja", "Ren"), ("wizard", "Aelira"), ("girl", "Yuki"), ("boy", "Kai"),
    ]:
        if noun in lower and label not in found:
            found.append(label)
    return found[:2] or ["Hero"]


def _parse_script_lines(raw_text: str) -> List[Dict[str, str]]:
    """
    Parse either multi-line screenplay (`Speaker: dialogue` / `[SHOT: action]`)
    or plain descriptive prose into structured beats.
    """
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    beats: List[Dict[str, str]] = []

    if len(lines) >= 2:
        for ln in lines:
            m = re.match(r"^([A-Za-z0-9_\u0900-\u097F ]{2,24}):\s*(.+)$", ln)
            if m:
                spk = m.group(1).strip()
                txt = m.group(2).strip()
                if spk.upper() in ("SCENE", "ENV", "LOCATION"):
                    beats.append({"type": "env", "text": txt})
                elif spk.upper() in ("ACTION", "VISUAL", "SHOT"):
                    beats.append({"type": "action", "text": txt})
                else:
                    beats.append({"type": "dialogue", "speaker": spk, "text": txt})
            else:
                beats.append({"type": "action", "text": ln})
        return beats

    # Single paragraph -> split sentences
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", raw_text.strip()) if s.strip()]
    for s in sentences:
        beats.append({"type": "dialogue", "speaker": "Narrator", "text": s})
    return beats


def compose_shot_prompt(
    shot: Dict[str, Any],
    characters_by_id: Dict[str, Dict[str, Any]],
    environments_by_id: Dict[str, Dict[str, Any]],
    style: str = "cinema",
) -> Dict[str, str]:
    """Build a consistent shot prompt within CLIP's token budget preserving setting + character + action."""
    parts: List[str] = []
    framing = shot.get("camera_framing") or "medium shot"
    action = (shot.get("action") or "").strip()
    parts.append(f"{framing}, {action}" if action else framing)

    env = environments_by_id.get(shot.get("environment_id") or "")
    if env:
        env_desc = ", ".join(x for x in (env.get("description"), env.get("lighting")) if x)
        if env_desc:
            parts.append(env_desc)

    for cid in shot.get("character_ids") or []:
        ch = characters_by_id.get(cid)
        if ch:
            desc = ", ".join(
                x for x in (ch.get("appearance"), ch.get("clothing")) if x
            )
            if desc:
                parts.append(desc)

    raw_prompt = ", ".join(p for p in parts if p)
    return enhance_prompt(raw_prompt, style=style, for_video=True)


def create_and_plan_project(
    payload: Dict[str, Any],
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Create a new SQLite project, run AI Director breakdown (Characters, Environments,
    Scenes, Shots), and schedule resumable workflow tasks.
    """
    brief = (payload.get("brief") or "").strip()
    script_text = (payload.get("script_text") or brief).strip()
    if not script_text:
        raise ValueError("Project brief or script cannot be empty.")

    lang = payload.get("language") or ("hi" if _contains_devanagari(script_text) else "en")
    style = payload.get("style") or "cinema"
    tts_engine = payload.get("tts_engine") or "auto"
    video_backend = payload.get("video_backend") or "local_cinema"
    width = int(payload.get("width") or 1280)
    height = int(payload.get("height") or 720)
    target_dur = float(payload.get("target_duration_sec") or 24.0)

    proj = create_project(
        {
            "title": payload.get("title") or brief[:48] or "AI Production",
            "brief": brief or script_text[:200],
            "script_text": script_text,
            "project_type": payload.get("project_type") or "short_film",
            "target_duration_sec": target_dur,
            "language": lang,
            "aspect_ratio": payload.get("aspect_ratio") or ("9:16" if height > width else ("1:1" if width == height else "16:9")),
            "width": width,
            "height": height,
            "style": style,
            "video_backend": video_backend,
            "tts_engine": tts_engine,
            "music_prompt": payload.get("music_prompt") or "warm atmospheric cinematic soundtrack with gentle strings and flute",
            "sfx_mode": payload.get("sfx_mode") or "dsp",
            "sfx_value": payload.get("sfx_value") or "river",
            "transition": payload.get("transition") or "dissolve",
            "transition_dur": float(payload.get("transition_dur") if payload.get("transition_dur") is not None else 0.6),
            "studio_mode": payload.get("studio_mode") or "creator",
            "status": "planned",
        },
        db_path=db_path,
    )
    pid = proj["id"]

    beats = _parse_script_lines(script_text)

    # Extract Environment Bible
    is_anim = is_animation_style(style)
    env_texts = [b["text"] for b in beats if b["type"] == "env"]
    env_desc = env_texts[0] if env_texts else (brief or ("sunlit colorful animated town sky and cobbled street" if is_anim else "scenic riverside courtyard under glowing twilight sky"))
    env = create_environment(
        {
            "project_id": pid,
            "name": "Primary Location",
            "description": env_desc,
            "palette": "vibrant luminous cel-shaded palette, rich sky gradients" if is_anim else "warm amber gold, deep slate shadows, natural earth tones",
            "lighting": "bright expressive rim light, crisp shadows" if is_anim else "soft golden directional rim light, natural atmospheric depth",
            "atmosphere": "clear lively air with subtle drifting particles" if is_anim else "calm serene air with gentle drifting mist",
            "time_of_day": "bright afternoon" if is_anim else "golden hour",
            "approved": 0,
        },
        db_path=db_path,
    )

    # Extract Character Bibles
    speaker_names: List[str] = []
    for b in beats:
        if b["type"] == "dialogue":
            sp = b["speaker"]
            if sp not in speaker_names:
                speaker_names.append(sp)
    if not speaker_names or speaker_names == ["Narrator"]:
        inferred = _extract_prose_characters(script_text)
        speaker_names = inferred if speaker_names == ["Narrator"] or not speaker_names else speaker_names

    char_map: Dict[str, Dict[str, Any]] = {}
    voice_pool = (
        _DEFAULT_CHAR_VOICES_HI
        if lang == "hi"
        else (_DEFAULT_KOKORO_VOICES if tts_engine == "kokoro" else _DEFAULT_CHAR_VOICES_EN)
    )
    for idx, name in enumerate(speaker_names):
        look = _infer_character_look(name, script_text, idx, style=style)
        ch = create_character(
            {
                "project_id": pid,
                "name": name,
                "role": look["role"],
                "appearance": look["appearance"],
                "clothing": look["clothing"],
                "distinguishing_features": look["distinguishing_features"],
                "voice_id": voice_pool[idx % len(voice_pool)],
                "tts_engine": tts_engine,
                "approved": 0,
            },
            db_path=db_path,
        )
        char_map[name] = ch

    # Create Scene
    scene = create_scene(
        {
            "project_id": pid,
            "order_index": 0,
            "title": "Scene 1 — Main Sequence",
            "environment_id": env["id"],
            "summary": brief or script_text[:180],
            "mood": style,
            "sfx_preset": proj["sfx_value"],
        },
        db_path=db_path,
    )

    # Build 3-5 controllable Shots
    action_beats = [b for b in beats if b["type"] in ("dialogue", "action")]
    if len(action_beats) == 1:
        # Expand 1 line into 3 cohesive visual shots so we hit 20-30s multi-shot cinema flow
        b0 = action_beats[0]
        action_beats = [
            {"type": "dialogue", "speaker": b0.get("speaker", "Narrator"), "text": b0["text"], "action_hint": "establishing scene arrival"},
            {"type": "action", "text": f"Close cinematic moment reacting to: {b0['text']}", "action_hint": "emotional close-up detail"},
            {"type": "action", "text": f"Atmospheric finale echoing: {b0['text']}", "action_hint": "serene wide horizon reveal"},
        ]

    num_shots = max(1, min(6, len(action_beats)))
    per_shot_dur = max(4.0, min(8.0, round(target_dur / num_shots, 1)))
    chars_by_id = {c["id"]: c for c in char_map.values()}
    envs_by_id = {env["id"]: env}

    created_shots: List[Dict[str, Any]] = []
    for idx, beat in enumerate(action_beats[:6]):
        spk_name = beat.get("speaker")
        ch = char_map.get(spk_name) if spk_name else list(char_map.values())[0]
        char_ids = [ch["id"]] if ch else []
        # Include other lead characters in establishing wide shots
        if idx == 0 and len(char_map) > 1:
            char_ids = [c["id"] for c in list(char_map.values())[:2]]

        dialogue_txt = beat["text"] if beat["type"] == "dialogue" else ""
        action_txt = beat.get("action_hint") or (
            f"{spk_name} speaking thoughtfully: {dialogue_txt}" if dialogue_txt else beat["text"]
        )

        shot_draft = {
            "project_id": pid,
            "scene_id": scene["id"],
            "order_index": idx,
            "duration_sec": per_shot_dur,
            "camera_framing": _FRAMING_CYCLE[idx % len(_FRAMING_CYCLE)],
            "camera_movement": _MOTION_CYCLE[idx % len(_MOTION_CYCLE)],
            "character_ids": char_ids,
            "environment_id": env["id"],
            "action": action_txt,
            "lighting": env["lighting"],
            "dialogue_text": dialogue_txt,
            "speaker_character_id": ch["id"] if (ch and dialogue_txt) else None,
            "sfx_cue": proj["sfx_value"],
        }
        prompts = compose_shot_prompt(shot_draft, chars_by_id, envs_by_id, style=style)
        shot_draft["visual_prompt"] = prompts["prompt"]
        shot_draft["negative_prompt"] = prompts["negative_prompt"]
        created_shots.append(create_shot(shot_draft, db_path=db_path))

    # Schedule resumable dependency tasks
    schedule_project_tasks(pid, db_path=db_path)
    return proj


def schedule_project_tasks(project_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Create initial task graph for character refs, env refs, storyboards, audio, and video shots."""
    from backend.database.repositories import get_project

    proj = get_project(project_id, db_path=db_path)
    if not proj:
        raise ValueError(f"Project {project_id} not found.")

    chars = list_characters(project_id, db_path=db_path)
    envs = list_environments(project_id, db_path=db_path)
    shots = list_shots(project_id, db_path=db_path)
    style = proj.get("style") or "cinema"
    prof = STYLE_PROFILES.get(style, STYLE_PROFILES["cinema"])

    w, h = int(proj["width"]), int(proj["height"])
    sb_w, sb_h = (768, 432) if w > h else ((432, 768) if h > w else (512, 512))

    # 1. Bible reference tasks (parallel) — clean neutral background on characters enables 2D cutout rigging
    use_anim_ckpt = is_animation_style(style)
    pref_img_model = "mistoon-anime" if use_anim_ckpt else None
    char_task_ids: List[str] = []
    for ch in chars:
        ch_payload: Dict[str, Any] = {
            "character_id": ch["id"],
            "prompt": enhance_prompt(
                f"full body front view character sheet, {ch['appearance']}, {ch['clothing']}, {ch['distinguishing_features']}, isolated on plain clean white studio background",
                style=style,
                for_video=False,
            )["prompt"],
            "negative_prompt": prof["negative"],
            "width": 512,
            "height": 512,
        }
        if pref_img_model:
            ch_payload["preferred_model"] = pref_img_model
        t = create_task(
            {
                "project_id": project_id,
                "stage": "character_ref",
                "task_type": "character_ref",
                "title": f"Character Bible: {ch['name']}",
                "payload": ch_payload,
            },
            db_path=db_path,
        )
        char_task_ids.append(t["id"])

    env_task_ids: List[str] = []
    for env in envs:
        env_payload: Dict[str, Any] = {
            "environment_id": env["id"],
            "prompt": enhance_prompt(
                f"establishing background scene art without people, {env['description']}, {env['palette']}, {env['lighting']}, {env['time_of_day']}",
                style=style,
                for_video=False,
            )["prompt"],
            "negative_prompt": prof["negative"],
            "width": sb_w,
            "height": sb_h,
        }
        if pref_img_model:
            env_payload["preferred_model"] = pref_img_model
        t = create_task(
            {
                "project_id": project_id,
                "stage": "env_ref",
                "task_type": "env_ref",
                "title": f"Environment Bible: {env['name']}",
                "payload": env_payload,
            },
            db_path=db_path,
        )
        env_task_ids.append(t["id"])

    # 2. Storyboard, Voice, and Video tasks per shot
    chars_by_id = {c["id"]: c for c in chars}
    envs_by_id = {e["id"]: e for e in envs}
    bible_deps = char_task_ids + env_task_ids

    pref_video_model = {
        "local_animatediff_lightning": "animatediff-lightning",
        "local_animatediff_anime": "animatediff-lightning",
        "local_cartoon_2d": "cartoon-2d-animator",
        "local_cinema": "local-cinema-motion",
        "local_storyboard": "ffmpeg-kenburns-fallback",
        "colab_gpu": "colab-wan21",
        "colab_i2v_chain": "colab-ltx-i2v",
    }.get(proj.get("video_backend") or "local_cinema", "local-cinema-motion")

    tasks: List[Dict[str, Any]] = []
    for idx, shot in enumerate(shots):
        # Ensure shot prompt stays synced with latest bible descriptions
        prompts = compose_shot_prompt(shot, chars_by_id, envs_by_id, style=style)
        update_shot(
            shot["id"],
            {"visual_prompt": prompts["prompt"], "negative_prompt": prompts["negative_prompt"]},
            db_path=db_path,
        )

        sb_payload: Dict[str, Any] = {
            "prompt": prompts["prompt"],
            "negative_prompt": prompts["negative_prompt"],
            "width": sb_w,
            "height": sb_h,
        }
        if pref_img_model:
            sb_payload["preferred_model"] = pref_img_model

        sb_task = create_task(
            {
                "project_id": project_id,
                "shot_id": shot["id"],
                "stage": "storyboard",
                "task_type": "storyboard",
                "title": f"Storyboard Shot {idx + 1}",
                "depends_on": bible_deps,
                "payload": sb_payload,
            },
            db_path=db_path,
        )
        tasks.append(sb_task)

        if (shot.get("dialogue_text") or "").strip():
            spk = chars_by_id.get(shot.get("speaker_character_id") or "")
            v_task = create_task(
                {
                    "project_id": project_id,
                    "shot_id": shot["id"],
                    "stage": "voice",
                    "task_type": "tts",
                    "title": f"Dialogue Shot {idx + 1} ({spk['name'] if spk else 'Narrator'})",
                    "payload": {
                        "text": shot["dialogue_text"],
                        "voice": spk.get("voice_id") if spk else None,
                        "preferred_model": "kokoro-onnx" if proj.get("tts_engine") == "kokoro" else (
                            "mms-tts-hin" if proj.get("tts_engine") == "mms-hin" else "edge-tts"
                        ),
                    },
                },
                db_path=db_path,
            )
            tasks.append(v_task)

        vid_task = create_task(
            {
                "project_id": project_id,
                "shot_id": shot["id"],
                "stage": "video",
                "task_type": "video",
                "title": f"Video Shot {idx + 1}",
                "depends_on": [sb_task["id"]],
                "payload": {
                    "prompt": prompts["prompt"],
                    "negative_prompt": prompts["negative_prompt"],
                    "preferred_model": pref_video_model,
                    "width": w,
                    "height": h,
                    "duration_sec": float(shot.get("duration_sec") or 5.0),
                    "motion": shot.get("camera_movement") or "zoom_in",
                    "subtitle": shot.get("dialogue_text") or "",
                },
            },
            db_path=db_path,
        )
        tasks.append(vid_task)

    # 3. Project-wide Music & SFX tasks
    if (proj.get("music_prompt") or "").strip():
        tasks.append(
            create_task(
                {
                    "project_id": project_id,
                    "stage": "music",
                    "task_type": "music",
                    "title": "Background Music Score",
                    "payload": {
                        "prompt": proj["music_prompt"],
                        "duration_sec": min(20.0, max(6.0, float(proj["target_duration_sec"]))),
                    },
                },
                db_path=db_path,
            )
        )

    if (proj.get("sfx_mode") or "dsp") != "none":
        tasks.append(
            create_task(
                {
                    "project_id": project_id,
                    "stage": "sfx",
                    "task_type": "sfx",
                    "title": f"Ambience & SFX ({proj['sfx_value']})",
                    "payload": {
                        "preferred_model": "audioldm-sfx" if proj["sfx_mode"] == "ai" else "dsp-sfx",
                        "prompt": proj["sfx_value"],
                        "preset": proj["sfx_value"],
                        "duration_sec": min(20.0, max(5.0, float(proj["target_duration_sec"]))),
                    },
                },
                db_path=db_path,
            )
        )

    update_project(project_id, {"status": "scheduled"}, db_path=db_path)
    return tasks
