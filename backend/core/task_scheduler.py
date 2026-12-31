"""
Resumable Task Scheduler & Checkpoint Recovery Engine (Section 5A & 5D).
Executes project tasks in topological dependency order, enforces approval gates,
runs QC on every generated asset, and recovers failed/interrupted tasks without
re-running completed work.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.agents.quality_control import run_asset_qc
from backend.config import OUTPUTS_DIR, PROJECTS_DIR
from backend.core.adapters import get_adapter
from backend.core.model_router import select_model
from backend.engines.gpu_manager import gpu_slot
from backend.database.repositories import (
    create_asset,
    get_asset,
    get_project,
    get_shot,
    get_task,
    list_tasks,
    update_asset,
    update_character,
    update_environment,
    update_shot,
    update_task,
)


def _to_url(path: Path) -> Optional[str]:
    try:
        rel = path.resolve().relative_to(OUTPUTS_DIR.resolve())
        return "/outputs/" + str(rel).replace("\\", "/")
    except Exception:
        pass
    try:
        rel = path.resolve().relative_to(PROJECTS_DIR.resolve())
        return "/projects-files/" + str(rel).replace("\\", "/")
    except Exception:
        return None


def _asset_output_path(project_id: str, stage: str, task_type: str, shot_id: Optional[str]) -> Path:
    base = PROJECTS_DIR / project_id / "assets"
    base.mkdir(parents=True, exist_ok=True)
    ext = ".png"
    if task_type == "video":
        ext = ".mp4"
    elif task_type in ("tts", "music", "sfx", "ambience"):
        ext = ".wav"
    tag = shot_id or stage
    return base / f"{stage}_{tag}_{uuid.uuid4().hex[:6]}{ext}"


def _fallback_model_for(task_type: str, failed_model: str, payload: Dict[str, Any]) -> tuple[Optional[str], Dict[str, Any]]:
    """Degrade gracefully when a heavy model fails due to VRAM/cloud/network limits."""
    new_payload = dict(payload)
    if task_type == "video":
        if failed_model in ("colab-wan21", "colab-ltx-i2v", "animatediff-lightning"):
            if (payload.get("style") or "").lower() in ("anime", "ghibli", "cartoon", "pixar_3d"):
                return "cartoon-2d-animator", new_payload
            return "local-cinema-motion", new_payload
        if failed_model == "local-cinema-motion":
            new_payload["width"] = min(1280, int(new_payload.get("width") or 1280))
            new_payload["height"] = min(720, int(new_payload.get("height") or 720))
            return "ffmpeg-kenburns-fallback", new_payload
    if task_type in ("image", "storyboard", "character_ref", "env_ref"):
        if failed_model != "sd-turbo":
            new_payload["width"] = 512
            new_payload["height"] = 512
            return "sd-turbo", new_payload
    if task_type in ("sfx", "ambience") and failed_model != "dsp-sfx":
        return "dsp-sfx", new_payload
    if task_type == "tts" and failed_model == "edge-tts":
        return "kokoro-onnx", new_payload
    return None, new_payload


def execute_single_task(
    task_id: str,
    quality_target: str = "balanced",
    allow_colab: bool = True,
    enforce_gates: bool = True,
    runner_override: Optional[Callable[[str, str, Dict[str, Any], Path], Dict[str, Any]]] = None,
    hardware_override: Optional[Dict[str, Any]] = None,
    installed_override: Optional[Dict[str, bool]] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute one resumable task with QC validation and automatic checkpoint/fallback."""
    task = get_task(task_id, db_path=db_path)
    if not task:
        raise ValueError(f"Task {task_id} not found.")
    if task["status"] == "COMPLETE" and task.get("output_asset_id"):
        return task

    proj = get_project(task["project_id"], db_path=db_path)
    if not proj:
        raise ValueError(f"Project {task['project_id']} not found.")

    # 1. Dependency gate
    all_tasks = {t["id"]: t for t in list_tasks(task["project_id"], db_path=db_path)}
    for dep_id in task.get("depends_on", []):
        dep = all_tasks.get(dep_id)
        if not dep or dep["status"] != "COMPLETE":
            return update_task(
                task_id,
                {"status": "QUEUED", "error_message": f"Waiting for prerequisite task {dep_id}."},
                db_path=db_path,
            ) or task

    # 2. Human approval gate check & linked asset enrichment
    payload = dict(task.get("payload") or {})
    if task["stage"] == "video":
        payload.setdefault("style", proj.get("style") or "cinema")
    if task["stage"] == "video" and task.get("shot_id"):
        shot = get_shot(task["shot_id"], db_path=db_path)
        if enforce_gates and shot and not shot.get("storyboard_approved"):
            return update_task(
                task_id,
                {"status": "PAUSED", "error_message": "Waiting for storyboard approval gate."},
                db_path=db_path,
            ) or task
        if shot:
            if shot.get("storyboard_asset_id") and not payload.get("storyboard_path"):
                sb_asset = get_asset(shot["storyboard_asset_id"], db_path=db_path)
                if sb_asset:
                    payload["storyboard_path"] = sb_asset["file_path"]
            if shot.get("voice_asset_id") and not payload.get("voice_path"):
                v_asset = get_asset(shot["voice_asset_id"], db_path=db_path)
                if v_asset:
                    payload["voice_path"] = v_asset["file_path"]
            if shot.get("environment_id") and not payload.get("env_ref_path"):
                from backend.database.repositories import get_environment

                env_obj = get_environment(shot["environment_id"], db_path=db_path)
                if env_obj and env_obj.get("reference_asset_id"):
                    ea = get_asset(env_obj["reference_asset_id"], db_path=db_path)
                    if ea:
                        payload["env_ref_path"] = ea["file_path"]
            if shot.get("character_ids") and not payload.get("character_ref_path"):
                from backend.database.repositories import get_character

                ch_obj = get_character(shot["character_ids"][0], db_path=db_path)
                if ch_obj and ch_obj.get("reference_asset_id"):
                    ca = get_asset(ch_obj["reference_asset_id"], db_path=db_path)
                    if ca:
                        payload["character_ref_path"] = ca["file_path"]

    # 3. Route model
    preferred = payload.get("preferred_model") or task.get("model_key") or None
    route = select_model(
        task_type=task["task_type"],
        quality_target=quality_target,
        preferred_model=preferred,
        allow_colab=allow_colab,
        hardware_override=hardware_override,
        installed_override=installed_override,
        style=payload.get("style") or proj.get("style"),
    )
    selected_model = route.get("selected_model")
    if not selected_model:
        return update_task(
            task_id,
            {
                "status": "FAILED",
                "error_message": route.get("reason") or "No feasible model available.",
                "log_text": str(route.get("rejected") or ""),
            },
            db_path=db_path,
        ) or task

    attempts = int(task.get("attempts") or 0) + 1
    update_task(
        task_id,
        {
            "status": "RUNNING",
            "attempts": attempts,
            "target_worker": route["target_worker"],
            "model_key": selected_model,
            "error_message": "",
        },
        db_path=db_path,
    )

    out_path = _asset_output_path(task["project_id"], task["stage"], task["task_type"], task.get("shot_id"))

    def _run_model(mkey: str, pl: Dict[str, Any]) -> Dict[str, Any]:
        if runner_override is not None:
            return runner_override(task["task_type"], mkey, pl, out_path)
        adapter = get_adapter(task["task_type"])
        return adapter.run(mkey, pl, out_path)

    last_err = ""
    used_model = selected_model
    res: Optional[Dict[str, Any]] = None

    try:
        res = _run_model(selected_model, payload)
    except Exception as exc:
        last_err = str(exc)
        # Step 5D.4-6: one automatic retry or compatible fallback model
        fb_model, fb_payload = _fallback_model_for(task["task_type"], selected_model, payload)
        if fb_model and (runner_override is not None or select_model(task["task_type"], preferred_model=fb_model, allow_colab=False).get("selected_model")):
            try:
                used_model = fb_model
                payload = fb_payload
                res = _run_model(fb_model, fb_payload)
                last_err = ""
            except Exception as exc2:
                last_err = f"{last_err} | fallback({fb_model}) failed: {exc2}"

    if res is None or last_err:
        return update_task(
            task_id,
            {
                "status": "FAILED",
                "resumable": True,
                "error_message": last_err or "Unknown execution failure.",
                "log_text": f"Attempt {attempts} with model={used_model} failed: {last_err}",
            },
            db_path=db_path,
        ) or task

    # 4. Run Quality Control on generated output
    out_file = Path(res["file_path"])
    qc = run_asset_qc(
        task["stage"],
        out_file,
        expected_w=payload.get("width"),
        expected_h=payload.get("height"),
    )

    asset_kind = {
        "character_ref": "character_ref",
        "env_ref": "env_ref",
        "storyboard": "storyboard",
        "video": "video",
        "voice": "voice",
        "music": "music",
        "sfx": "sfx",
        "ambience": "ambience",
    }.get(task["stage"], task["task_type"])

    asset = create_asset(
        {
            "project_id": task["project_id"],
            "shot_id": task.get("shot_id"),
            "kind": asset_kind,
            "file_path": str(out_file),
            "url": _to_url(out_file),
            "model_key": res.get("model_key") or used_model,
            "params": payload,
            "qc_status": qc["status"],
            "qc_report": qc,
            "approved": bool(qc["status"] == "PASS" and not enforce_gates),
            "compute_sec": float(res.get("compute_sec") or 0.0),
        },
        db_path=db_path,
    )

    # Link asset back to Shot / Character / Environment
    if task.get("shot_id"):
        if task["stage"] == "storyboard":
            update_shot(
                task["shot_id"],
                {
                    "storyboard_asset_id": asset["id"],
                    "storyboard_approved": 0 if enforce_gates else 1,
                    "status": "storyboard_ready",
                },
                db_path=db_path,
            )
        elif task["stage"] == "video":
            update_shot(
                task["shot_id"],
                {
                    "video_asset_id": asset["id"],
                    "video_approved": 1 if qc["status"] == "PASS" and not enforce_gates else 0,
                    "status": "video_ready" if qc["status"] != "FAIL" else "qc_failed",
                },
                db_path=db_path,
            )
        elif task["stage"] == "voice":
            update_shot(task["shot_id"], {"voice_asset_id": asset["id"]}, db_path=db_path)

    if task["stage"] == "character_ref" and payload.get("character_id"):
        update_character(
            payload["character_id"],
            {"reference_asset_id": asset["id"], "approved": 0 if enforce_gates else 1},
            db_path=db_path,
        )
    if task["stage"] == "env_ref" and payload.get("environment_id"):
        update_environment(
            payload["environment_id"],
            {"reference_asset_id": asset["id"], "approved": 0 if enforce_gates else 1},
            db_path=db_path,
        )

    final_status = "COMPLETE" if qc["status"] != "FAIL" else "REVIEW"
    if qc["status"] == "FAIL":
        update_asset(asset["id"], {"approved": False}, db_path=db_path)

    return update_task(
        task_id,
        {
            "status": final_status,
            "model_key": res.get("model_key") or used_model,
            "output_asset_id": asset["id"],
            "error_message": "; ".join(qc.get("issues") or []),
            "log_text": f"Completed via {used_model} ({route['target_worker']}) | QC={qc['status']}",
        },
        db_path=db_path,
    ) or task


def run_project_tasks(
    project_id: str,
    stages: Optional[List[str]] = None,
    quality_target: str = "balanced",
    allow_colab: bool = True,
    enforce_gates: bool = True,
    include_failed: bool = True,
    runner_override: Optional[Callable[[str, str, Dict[str, Any], Path], Dict[str, Any]]] = None,
    hardware_override: Optional[Dict[str, Any]] = None,
    installed_override: Optional[Dict[str, bool]] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Execute all pending/resumable tasks for a project matching `stages`.
    Completed tasks are NEVER re-executed.
    """
    tasks = list_tasks(project_id, db_path=db_path)
    runnable_statuses = {"QUEUED", "PAUSED"}
    if include_failed:
        runnable_statuses.update({"FAILED", "REVIEW"})

    executed: List[Dict[str, Any]] = []
    try:
        for t in tasks:
            if stages and t["stage"] not in stages:
                continue
            if t["status"] == "COMPLETE":
                continue
            if t["status"] not in runnable_statuses:
                continue
            res = execute_single_task(
                t["id"],
                quality_target=quality_target,
                allow_colab=allow_colab,
                enforce_gates=enforce_gates,
                runner_override=runner_override,
                hardware_override=hardware_override,
                installed_override=installed_override,
                db_path=db_path,
            )
            executed.append(res)
    finally:
        if runner_override is None:
            gpu_slot.unload()
    return executed
