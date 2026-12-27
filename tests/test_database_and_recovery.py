"""Acceptance tests for SQLite persistence, restart recovery, approval gates, and task checkpointing."""

from __future__ import annotations

import os
from pathlib import Path
from PIL import Image

from backend.agents.director import create_and_plan_project
from backend.core.task_scheduler import execute_single_task, run_project_tasks
from backend.database.db import get_conn, init_db
from backend.database.repositories import (
    get_project_bundle,
    list_tasks,
    update_shot,
    update_task,
)


def _dummy_png(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Create textured non-black image so QC passes
    img = Image.new("RGB", (512, 512))
    px = img.load()
    for y in range(512):
        for x in range(512):
            px[x, y] = ((x * 3) % 255, (y * 5) % 255, ((x + y) * 2) % 255)
    img.save(out_path, format="PNG")
    return out_path


def _dummy_mp4(out_path: Path) -> Path:
    import imageio.v2 as iio
    import numpy as np

    out_path.parent.mkdir(parents=True, exist_ok=True)
    frame = np.zeros((256, 256, 3), dtype=np.uint8)
    frame[:, :, 0] = np.linspace(20, 220, 256, dtype=np.uint8)[None, :]
    frame[:, :, 1] = np.linspace(40, 200, 256, dtype=np.uint8)[:, None]
    frame[:, :, 2] = 110
    writer = iio.get_writer(str(out_path), fps=12, codec="libx264", pixelformat="yuv420p")
    try:
        for i in range(16):
            writer.append_data(np.roll(frame, i * 4, axis=1))
    finally:
        writer.close()
    return out_path


def test_project_persistence_and_orphan_recovery(tmp_path: Path) -> None:
    db = tmp_path / "test_studio.db"
    init_db(db)

    proj = create_and_plan_project(
        {
            "title": "Restart Test",
            "brief": "A traveler arrives at an ancient mountain shrine at dawn.",
            "script_text": "Dadaji: Welcome to the mountain shrine.\nAarav: Look at the golden sunrise.",
            "target_duration_sec": 22.0,
        },
        db_path=db,
    )
    tasks = list_tasks(proj["id"], db_path=db)
    assert len(tasks) >= 6

    # Simulate an app crash mid-task (one task stuck in RUNNING)
    update_task(tasks[0]["id"], {"status": "RUNNING"}, db_path=db)

    # Simulate restart by calling init_db(db) again
    init_db(db)
    bundle = get_project_bundle(proj["id"], db_path=db)
    assert bundle is not None
    assert bundle["project"]["title"] == "Restart Test"
    reloaded_t0 = next(t for t in bundle["tasks"] if t["id"] == tasks[0]["id"])
    assert reloaded_t0["status"] == "FAILED"
    assert reloaded_t0["resumable"] == 1


def test_task_recovery_retries_only_failed_and_preserves_completed(tmp_path: Path) -> None:
    db = tmp_path / "test_recovery.db"
    init_db(db)
    proj = create_and_plan_project(
        {
            "title": "Recovery Test",
            "brief": "Two friends explore a calm forest river.",
            "script_text": "Maya: Listen to the river.\nRohan: The morning mist is clearing.",
            "sfx_mode": "none",
            "music_prompt": "",
        },
        db_path=db,
    )

    calls: list[str] = []
    fail_once = {"flag": True}

    def fake_runner(task_type: str, model_key: str, payload: dict, out_path: Path) -> dict:
        calls.append(f"{task_type}:{out_path.stem}")
        if task_type == "storyboard" and fail_once["flag"]:
            fail_once["flag"] = False
            raise RuntimeError("Simulated GPU disconnect")
        if task_type in ("character_ref", "env_ref", "storyboard"):
            _dummy_png(out_path)
            return {"file_path": str(out_path), "model_key": model_key, "compute_sec": 0.1}
        raise AssertionError(f"Unexpected task type {task_type}")

    # Run bibles + storyboards: bibles succeed, first storyboard fails
    run_project_tasks(
        proj["id"],
        stages=["character_ref", "env_ref", "storyboard"],
        enforce_gates=False,
        runner_override=fake_runner,
        installed_override={"realistic-vision-v51": True, "sd-turbo": True},
        db_path=db,
    )
    bibles_calls_before = [c for c in calls if c.startswith("character_ref") or c.startswith("env_ref")]
    tasks_mid = list_tasks(proj["id"], db_path=db)
    failed_sb = [t for t in tasks_mid if t["stage"] == "storyboard" and t["status"] == "FAILED"]
    assert len(failed_sb) == 1

    # Resume project: completed bible tasks must NOT run again!
    calls.clear()
    run_project_tasks(
        proj["id"],
        stages=["character_ref", "env_ref", "storyboard"],
        enforce_gates=False,
        include_failed=True,
        runner_override=fake_runner,
        installed_override={"realistic-vision-v51": True, "sd-turbo": True},
        db_path=db,
    )
    bibles_calls_after = [c for c in calls if c.startswith("character_ref") or c.startswith("env_ref")]
    assert len(bibles_calls_before) >= 2
    assert bibles_calls_after == []
    tasks_final = list_tasks(proj["id"], db_path=db)
    assert all(t["status"] == "COMPLETE" for t in tasks_final if t["stage"] in ("character_ref", "env_ref", "storyboard"))


def test_storyboard_approval_gate_blocks_video_until_approved(tmp_path: Path) -> None:
    db = tmp_path / "test_gate.db"
    init_db(db)
    proj = create_and_plan_project(
        {
            "title": "Gate Test",
            "brief": "Single hero walking in a quiet courtyard.",
            "script_text": "Aria: A new day begins.",
            "sfx_mode": "none",
            "music_prompt": "",
        },
        db_path=db,
    )

    def fake_runner(task_type: str, model_key: str, payload: dict, out_path: Path) -> dict:
        if task_type == "video":
            _dummy_mp4(out_path)
        else:
            _dummy_png(out_path)
        return {"file_path": str(out_path), "model_key": model_key, "compute_sec": 0.1}

    # Complete prerequisite bibles & storyboards with enforce_gates=True (storyboard_approved stays 0)
    run_project_tasks(
        proj["id"],
        stages=["character_ref", "env_ref", "storyboard"],
        enforce_gates=True,
        runner_override=fake_runner,
        installed_override={"realistic-vision-v51": True, "sd-turbo": True},
        db_path=db,
    )
    vid_tasks = [t for t in list_tasks(proj["id"], db_path=db) if t["stage"] == "video"]
    res_paused = execute_single_task(vid_tasks[0]["id"], enforce_gates=True, db_path=db)
    assert res_paused["status"] == "PAUSED"
    assert "approval" in res_paused["error_message"].lower()

    # Approve storyboard and verify task unblocks
    shot_id = vid_tasks[0]["shot_id"]
    update_shot(shot_id, {"storyboard_approved": 1}, db_path=db)
    update_task(vid_tasks[0]["id"], {"status": "QUEUED"}, db_path=db)
    res_ok = execute_single_task(
        vid_tasks[0]["id"],
        enforce_gates=True,
        runner_override=fake_runner,
        installed_override={"local-cinema-motion": True, "ffmpeg-kenburns-fallback": True},
        db_path=db,
    )
    assert res_ok["status"] == "REVIEW" or res_ok["status"] == "COMPLETE"
