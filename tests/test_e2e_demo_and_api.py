"""
End-to-End 20-30 Second Two-Character Multi-Shot Scene Demo & FastAPI Route Integration Tests.
Runs completely free-first with zero paid API keys.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend.agents.director import create_and_plan_project
from backend.agents.quality_control import inspect_video
from backend.app import app
from backend.core.task_scheduler import run_project_tasks
from backend.database.repositories import get_project_bundle
from backend.engines.timeline_engine import (
    build_timeline_from_project,
    export_project_archive,
    render_timeline,
)


def test_api_endpoints_and_ui_serving() -> None:
    client = TestClient(app)
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "Production Studio" in r_home.text
    assert "/static/css/styles.css?v=5" in r_home.text

    r_reg = client.get("/api/registry/models")
    assert r_reg.status_code == 200
    assert len(r_reg.json()["models"]) >= 10

    r_route = client.post("/api/registry/route", json={"task_type": "video", "quality_target": "balanced"})
    assert r_route.status_code == 200
    assert r_route.json()["selected_model"] is not None


def test_e2e_24sec_two_character_demo_scene_free_local() -> None:
    """
    Recommended Milestone (Page 11):
    Complete 20-30s scene with 2 characters, 3-4 shots, dialogue (Kokoro offline),
    music (MusicGen-Small), ambience/SFX (DSP river), storyboards (SD-Turbo),
    video assembly, quality control, timeline JSON, and ZIP archive — zero paid APIs.
    """
    proj = create_and_plan_project(
        {
            "title": "Sindhu Courtyard Demo (24s)",
            "brief": "At golden sunrise beside a sacred river courtyard, an elder sage and a young boy speak about wisdom.",
            "script_text": (
                "SCENE: Ancient stone river ghat courtyard at golden sunrise with calm glowing lanterns\n"
                "Dadaji: Long ago, travelers gathered by these waters to share stories of courage.\n"
                "Aarav: Did those stories really travel across oceans and mountains?\n"
                "Dadaji: Yes, whenever truth meets kindness, a story lives forever."
            ),
            "target_duration_sec": 24.0,
            "language": "en",
            "width": 1280,
            "height": 720,
            "style": "cinema",
            "video_backend": "local_storyboard",  # Fast SD-Turbo + 30fps Ken Burns HD
            "tts_engine": "kokoro",              # 100% offline free neural TTS
            "music_prompt": "serene flute and acoustic strings cinematic background",
            "sfx_mode": "dsp",
            "sfx_value": "river",
            "transition": "dissolve",
            "transition_dur": 0.6,
        }
    )
    pid = proj["id"]

    # Use fast sd-turbo for keyframes and 5s MusicGen stem (looped across 24s in FFmpeg mix)
    from backend.database.repositories import list_tasks, update_task
    for t in list_tasks(pid):
        if t["stage"] in ("character_ref", "env_ref", "storyboard"):
            pl = dict(t["payload"])
            pl["preferred_model"] = "sd-turbo"
            pl["width"] = 512
            pl["height"] = 512 if t["stage"] == "character_ref" else 320
            update_task(t["id"], {"payload": pl})
        elif t["stage"] == "music":
            pl = dict(t["payload"])
            pl["duration_sec"] = 5.0
            update_task(t["id"], {"payload": pl})

    # Run complete multi-stage production with auto-approve gates
    executed = run_project_tasks(
        pid,
        stages=["character_ref", "env_ref", "storyboard", "voice", "music", "sfx", "video"],
        quality_target="fast",
        allow_colab=False,
        enforce_gates=False,
    )
    assert len(executed) >= 8

    bundle = get_project_bundle(pid)
    assert bundle is not None
    assert len(bundle["characters"]) == 2
    assert len(bundle["shots"]) == 3
    # Verify Character & Environment references were attached to shots
    for sh in bundle["shots"]:
        assert sh["environment_id"] is not None
        assert len(sh["character_ids"]) >= 1
        assert "golden" in sh["visual_prompt"].lower() or "courtyard" in sh["visual_prompt"].lower()

    # Build timeline, render final MP4, check QC and editable ZIP archive
    tl = build_timeline_from_project(pid)
    assert len(tl["video_track"]) == 3
    assert len(tl["audio_tracks"]["dialogue"]) == 3

    render_res = render_timeline(pid)
    mp4_path = Path(render_res["file_path"])
    assert mp4_path.exists()

    qc = inspect_video(mp4_path, expected_w=1280, expected_h=720, min_duration_sec=15.0)
    assert qc["status"] in ("PASS", "REVIEW"), f"Unexpected QC failure: {qc}"
    assert qc["metrics"]["duration_sec"] >= 16.0
    assert qc["metrics"]["has_audio"] is True
    assert render_res["qc"]["sync"]["in_sync"] is True

    zip_path = export_project_archive(pid)
    assert zip_path.exists()
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert "project_bundle.json" in names
        assert "timeline.json" in names

    # Check free-first metrics ($0.00 paid cost)
    final_bundle = get_project_bundle(pid)
    assert final_bundle["metrics"]["paid_api_cost_usd"] == 0.0
    assert final_bundle["metrics"]["tasks_complete"] == final_bundle["metrics"]["tasks_total"]
