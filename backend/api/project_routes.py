"""
REST API routes for Project Management, AI Director, Character/Env Bibles,
Storyboard Approval Gates, Resumable Task Queue, Quality Control, Timeline & Export.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.agents.director import create_and_plan_project
from backend.agents.quality_control import run_asset_qc
from backend.core.model_registry import list_registry_status, probe_hardware
from backend.core.model_router import select_model
from backend.core.task_scheduler import execute_single_task, run_project_tasks
from backend.database.repositories import (
    delete_project,
    get_asset,
    get_project,
    get_project_bundle,
    get_shot,
    get_task,
    list_assets,
    list_projects,
    list_tasks,
    save_timeline,
    update_asset,
    update_character,
    update_environment,
    update_shot,
    update_task,
)
from backend.engines.timeline_engine import (
    build_timeline_from_project,
    export_project_archive,
    render_timeline,
)

router = APIRouter(prefix="/api", tags=["Production Studio"])

# Shared background job hook injected from app.py
_submit_job_fn: Optional[Callable[[str, Callable[[Callable[[str, int], None]], Dict[str, Any]]], str]] = None


def bind_job_submitter(fn: Callable[[str, Callable[[Callable[[str, int], None]], Dict[str, Any]]], str]) -> None:
    global _submit_job_fn
    _submit_job_fn = fn


def _submit(kind: str, fn: Callable[[Callable[[str, int], None]], Dict[str, Any]]) -> str:
    if _submit_job_fn is None:
        raise RuntimeError("Job submitter not bound.")
    return _submit_job_fn(kind, fn)


class ProjectCreateRequest(BaseModel):
    title: Optional[str] = None
    brief: str
    script_text: Optional[str] = None
    project_type: str = "short_film"
    target_duration_sec: float = 24.0
    language: Optional[str] = None
    width: int = 1280
    height: int = 720
    style: str = "cinema"
    video_backend: str = "local_cinema"
    tts_engine: str = "auto"
    music_prompt: str = "warm atmospheric cinematic soundtrack with gentle strings and flute"
    sfx_mode: str = "dsp"
    sfx_value: str = "river"
    transition: str = "dissolve"
    transition_dur: float = 0.6
    studio_mode: str = "creator"


class ProduceRequest(BaseModel):
    stages: Optional[List[str]] = None
    quality_target: str = "balanced"
    allow_colab: bool = True
    enforce_gates: bool = True


class ShotEditRequest(BaseModel):
    visual_prompt: Optional[str] = None
    dialogue_text: Optional[str] = None
    duration_sec: Optional[float] = None
    camera_movement: Optional[str] = None
    camera_framing: Optional[str] = None


class RouteCheckRequest(BaseModel):
    task_type: str
    quality_target: str = "balanced"
    preferred_model: Optional[str] = None
    allow_colab: bool = True
    require_commercial_safe: bool = False


# ---------------------------------------------------------------------------
# Model Registry & Router Endpoints
# ---------------------------------------------------------------------------

@router.get("/registry/models")
def api_registry_models(check_colab: bool = False):
    return {
        "hardware": probe_hardware(check_colab=check_colab),
        "models": list_registry_status(check_colab=check_colab),
    }


@router.post("/registry/route")
def api_registry_route(req: RouteCheckRequest):
    return select_model(
        task_type=req.task_type,
        quality_target=req.quality_target,
        preferred_model=req.preferred_model,
        allow_colab=req.allow_colab,
        require_commercial_safe=req.require_commercial_safe,
    )


# ---------------------------------------------------------------------------
# Projects & AI Director
# ---------------------------------------------------------------------------

@router.get("/projects")
def api_list_projects():
    return {"projects": list_projects()}


@router.post("/projects")
def api_create_project(req: ProjectCreateRequest):
    proj = create_and_plan_project(req.model_dump())
    return get_project_bundle(proj["id"])


@router.get("/projects/{project_id}")
def api_get_project(project_id: str):
    bundle = get_project_bundle(project_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Project not found")
    return bundle


@router.delete("/projects/{project_id}")
def api_delete_project(project_id: str):
    if not delete_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Bibles & Approval Gates
# ---------------------------------------------------------------------------

@router.post("/projects/{project_id}/bibles/generate")
def api_generate_bibles(project_id: str, auto_approve: bool = False):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress("Generating Character & Environment Bible reference sheets...", 25)
        res = run_project_tasks(
            project_id,
            stages=["character_ref", "env_ref"],
            enforce_gates=not auto_approve,
        )
        progress("Completed Bible references.", 100)
        return {"project_id": project_id, "tasks_executed": len(res), "bundle": get_project_bundle(project_id)}

    return {"job_id": _submit("bibles", _task)}


@router.post("/projects/{project_id}/characters/{character_id}/approve")
def api_approve_character(project_id: str, character_id: str, approved: bool = True):
    ch = update_character(character_id, {"approved": approved})
    if not ch or ch["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Character not found")
    if ch.get("reference_asset_id"):
        update_asset(ch["reference_asset_id"], {"approved": approved})
    return ch


@router.post("/projects/{project_id}/environments/{env_id}/approve")
def api_approve_environment(project_id: str, env_id: str, approved: bool = True):
    env = update_environment(env_id, {"approved": approved})
    if not env or env["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Environment not found")
    if env.get("reference_asset_id"):
        update_asset(env["reference_asset_id"], {"approved": approved})
    return env


# ---------------------------------------------------------------------------
# Storyboard Gate & Shot Controls
# ---------------------------------------------------------------------------

@router.post("/projects/{project_id}/storyboards/generate")
def api_generate_storyboards(project_id: str, auto_approve: bool = False):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress("Generating Storyboard frames for all shots...", 20)
        # Ensure bibles are ready first if queued
        run_project_tasks(project_id, stages=["character_ref", "env_ref"], enforce_gates=not auto_approve)
        res = run_project_tasks(project_id, stages=["storyboard"], enforce_gates=not auto_approve)
        progress("Storyboards ready for review.", 100)
        return {"project_id": project_id, "tasks_executed": len(res), "bundle": get_project_bundle(project_id)}

    return {"job_id": _submit("storyboards", _task)}


@router.post("/projects/{project_id}/shots/{shot_id}/approve-storyboard")
def api_approve_storyboard(project_id: str, shot_id: str, approved: bool = True):
    shot = get_shot(shot_id)
    if not shot or shot["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Shot not found")
    updated = update_shot(shot_id, {"storyboard_approved": approved})
    if shot.get("storyboard_asset_id"):
        update_asset(shot["storyboard_asset_id"], {"approved": approved})
    # Unpause any waiting video tasks for this shot
    if approved:
        for t in list_tasks(project_id):
            if t.get("shot_id") == shot_id and t["stage"] == "video" and t["status"] == "PAUSED":
                update_task(t["id"], {"status": "QUEUED", "error_message": ""})
    return updated


@router.patch("/projects/{project_id}/shots/{shot_id}")
def api_edit_shot(project_id: str, shot_id: str, req: ShotEditRequest):
    shot = get_shot(shot_id)
    if not shot or shot["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Shot not found")
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    return update_shot(shot_id, updates)


@router.post("/projects/{project_id}/shots/{shot_id}/regenerate")
def api_regenerate_shot(project_id: str, shot_id: str, stage: str = "storyboard", auto_approve: bool = False):
    shot = get_shot(shot_id)
    if not shot or shot["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Shot not found")
    target_task = next(
        (t for t in list_tasks(project_id) if t.get("shot_id") == shot_id and t["stage"] == stage),
        None,
    )
    if not target_task:
        raise HTTPException(status_code=404, detail=f"No {stage} task found for shot")
    update_task(target_task["id"], {"status": "QUEUED", "output_asset_id": None, "error_message": ""})

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress(f"Regenerating {stage} for shot...", 35)
        res = execute_single_task(target_task["id"], enforce_gates=not auto_approve)
        return {"task": res, "bundle": get_project_bundle(project_id)}

    return {"job_id": _submit(f"regen:{stage}", _task)}


# ---------------------------------------------------------------------------
# Full Production / Resumable Task Execution / Retry
# ---------------------------------------------------------------------------

@router.post("/projects/{project_id}/produce")
def api_produce_project(project_id: str, req: ProduceRequest):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        stages = req.stages or ["character_ref", "env_ref", "storyboard", "voice", "music", "sfx", "video"]
        tasks = [t for t in list_tasks(project_id) if t["stage"] in stages and t["status"] != "COMPLETE"]
        total = max(1, len(tasks))
        done = 0
        for st in stages:
            stage_tasks = [t for t in list_tasks(project_id) if t["stage"] == st and t["status"] != "COMPLETE"]
            for t in stage_tasks:
                progress(f"Running {t['title']} ({done + 1}/{total})...", min(90, int(10 + 80 * (done / total))))
                execute_single_task(
                    t["id"],
                    quality_target=req.quality_target,
                    allow_colab=req.allow_colab,
                    enforce_gates=req.enforce_gates,
                )
                done += 1

        # Build timeline and render if all video shots completed
        tl = build_timeline_from_project(project_id)
        all_vid_done = all(
            t["status"] == "COMPLETE" for t in list_tasks(project_id) if t["stage"] == "video"
        )
        render_res = None
        if all_vid_done and tl.get("video_track"):
            progress("Assembling timeline & exporting final HD MP4...", 93)
            render_res = render_timeline(project_id)
        progress("Production pass finished.", 100)
        return {"project_id": project_id, "render": render_res, "bundle": get_project_bundle(project_id)}

    return {"job_id": _submit("produce", _task)}


@router.post("/projects/{project_id}/resume")
def api_resume_project(project_id: str, enforce_gates: bool = True):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress("Resuming unfinished/failed tasks only...", 20)
        res = run_project_tasks(project_id, include_failed=True, enforce_gates=enforce_gates)
        tl = build_timeline_from_project(project_id)
        all_vid_done = all(
            t["status"] == "COMPLETE" for t in list_tasks(project_id) if t["stage"] == "video"
        )
        render_res = render_timeline(project_id) if (all_vid_done and tl.get("video_track")) else None
        progress("Resume complete.", 100)
        return {"resumed_tasks": len(res), "render": render_res, "bundle": get_project_bundle(project_id)}

    return {"job_id": _submit("resume", _task)}


@router.post("/projects/{project_id}/tasks/{task_id}/retry")
def api_retry_task(project_id: str, task_id: str, enforce_gates: bool = False):
    task = get_task(task_id)
    if not task or task["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Task not found")
    update_task(task_id, {"status": "QUEUED", "error_message": ""})

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress(f"Retrying {task['title']}...", 40)
        res = execute_single_task(task_id, enforce_gates=enforce_gates)
        return {"task": res, "bundle": get_project_bundle(project_id)}

    return {"job_id": _submit("retry_task", _task)}


# ---------------------------------------------------------------------------
# Quality Control, Timeline & Export Archive
# ---------------------------------------------------------------------------

@router.get("/projects/{project_id}/qc")
def api_project_qc(project_id: str):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    assets = list_assets(project_id)
    return {
        "project_id": project_id,
        "summary": {
            "total": len(assets),
            "pass": sum(1 for a in assets if a["qc_status"] == "PASS"),
            "review": sum(1 for a in assets if a["qc_status"] == "REVIEW"),
            "fail": sum(1 for a in assets if a["qc_status"] == "FAIL"),
        },
        "assets": assets,
    }


@router.post("/projects/{project_id}/qc/run")
def api_run_qc_scan(project_id: str):
    proj = get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    updated = []
    for a in list_assets(project_id):
        from pathlib import Path
        report = run_asset_qc(a["kind"], Path(a["file_path"]))
        updated.append(update_asset(a["id"], {"qc_status": report["status"], "qc_report": report}))
    return {"checked": len(updated), "assets": updated}


@router.get("/projects/{project_id}/timeline")
def api_get_timeline(project_id: str):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"timeline": build_timeline_from_project(project_id)}


@router.put("/projects/{project_id}/timeline")
def api_save_timeline(project_id: str, timeline: Dict[str, Any]):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"timeline": save_timeline(project_id, timeline)}


@router.post("/projects/{project_id}/export")
def api_export_project(project_id: str):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    def _task(progress: Callable[[str, int], None]) -> Dict[str, Any]:
        progress("Rendering edited timeline to final HD MP4...", 45)
        res = render_timeline(project_id)
        progress("Export finished.", 100)
        return res

    return {"job_id": _submit("export", _task)}


@router.get("/projects/{project_id}/archive")
def api_download_archive(project_id: str):
    if not get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    zip_path = export_project_archive(project_id)
    return FileResponse(str(zip_path), media_type="application/zip", filename=zip_path.name)
