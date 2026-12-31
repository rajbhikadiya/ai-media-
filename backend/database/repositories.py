"""
Repository CRUD helpers for SQLite-backed Projects, Bibles, Shots, Assets, Tasks, and Timelines.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.database.db import get_conn


def _row_to_dict(row: Any) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return dict(row)


def _rows_to_list(rows: Any) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def create_project(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = time.time()
    pid = data.get("id") or _new_id("proj")
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO projects (
                id, title, brief, script_text, project_type, target_duration_sec,
                language, aspect_ratio, width, height, style, video_backend,
                tts_engine, music_prompt, sfx_mode, sfx_value, transition,
                transition_dur, studio_mode, status, final_asset_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid,
                data.get("title") or "Untitled AI Production",
                data.get("brief") or "",
                data.get("script_text") or "",
                data.get("project_type") or "short_film",
                float(data.get("target_duration_sec") or 24.0),
                data.get("language") or "en",
                data.get("aspect_ratio") or "16:9",
                int(data.get("width") or 1280),
                int(data.get("height") or 720),
                data.get("style") or "cinema",
                data.get("video_backend") or "local_cinema",
                data.get("tts_engine") or "auto",
                data.get("music_prompt") or "",
                data.get("sfx_mode") or "dsp",
                data.get("sfx_value") or "wind",
                data.get("transition") or "dissolve",
                float(data.get("transition_dur") if data.get("transition_dur") is not None else 0.6),
                data.get("studio_mode") or "creator",
                data.get("status") or "draft",
                data.get("final_asset_id"),
                now,
                now,
            ),
        )
    return get_project(pid, db_path=db_path)  # type: ignore[return-value]


def update_project(pid: str, updates: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    allowed = {
        "title", "brief", "script_text", "project_type", "target_duration_sec",
        "language", "aspect_ratio", "width", "height", "style", "video_backend",
        "tts_engine", "music_prompt", "sfx_mode", "sfx_value", "transition",
        "transition_dur", "studio_mode", "status", "final_asset_id",
    }
    fields = [(k, v) for k, v in updates.items() if k in allowed]
    if not fields:
        return get_project(pid, db_path=db_path)
    fields.append(("updated_at", time.time()))
    clause = ", ".join(f"{k} = ?" for k, _ in fields)
    vals = [v for _, v in fields] + [pid]
    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE projects SET {clause} WHERE id = ?", vals)
    return get_project(pid, db_path=db_path)


def get_project(pid: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
    return _row_to_dict(row)


def list_projects(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
    return _rows_to_list(rows)


def delete_project(pid: str, db_path: Optional[Path] = None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Characters & Environments (Bibles)
# ---------------------------------------------------------------------------

def create_character(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    cid = data.get("id") or _new_id("char")
    now = time.time()
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO characters (
                id, project_id, name, role, appearance, clothing,
                distinguishing_features, voice_id, tts_engine,
                reference_asset_id, approved, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid,
                data["project_id"],
                data["name"],
                data.get("role") or "character",
                data.get("appearance") or "",
                data.get("clothing") or "",
                data.get("distinguishing_features") or "",
                data.get("voice_id"),
                data.get("tts_engine") or "auto",
                data.get("reference_asset_id"),
                int(bool(data.get("approved", False))),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM characters WHERE id = ?", (cid,)).fetchone()
    return dict(row)


def get_character(cid: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM characters WHERE id = ?", (cid,)).fetchone()
    return _row_to_dict(row)


def list_characters(project_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM characters WHERE project_id = ? ORDER BY created_at ASC",
            (project_id,),
        ).fetchall()
    return _rows_to_list(rows)


def update_character(cid: str, updates: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    allowed = {
        "name", "role", "appearance", "clothing", "distinguishing_features",
        "voice_id", "tts_engine", "reference_asset_id", "approved",
    }
    fields = [(k, (int(bool(v)) if k == "approved" else v)) for k, v in updates.items() if k in allowed]
    if not fields:
        return None
    clause = ", ".join(f"{k} = ?" for k, _ in fields)
    vals = [v for _, v in fields] + [cid]
    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE characters SET {clause} WHERE id = ?", vals)
        row = conn.execute("SELECT * FROM characters WHERE id = ?", (cid,)).fetchone()
    return _row_to_dict(row)


def create_environment(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    eid = data.get("id") or _new_id("env")
    now = time.time()
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO environments (
                id, project_id, name, description, palette, lighting,
                atmosphere, time_of_day, reference_asset_id, approved, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eid,
                data["project_id"],
                data["name"],
                data.get("description") or "",
                data.get("palette") or "",
                data.get("lighting") or "",
                data.get("atmosphere") or "",
                data.get("time_of_day") or "golden hour",
                data.get("reference_asset_id"),
                int(bool(data.get("approved", False))),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM environments WHERE id = ?", (eid,)).fetchone()
    return dict(row)


def get_environment(eid: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM environments WHERE id = ?", (eid,)).fetchone()
    return _row_to_dict(row)


def list_environments(project_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM environments WHERE project_id = ? ORDER BY created_at ASC",
            (project_id,),
        ).fetchall()
    return _rows_to_list(rows)


def update_environment(eid: str, updates: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    allowed = {
        "name", "description", "palette", "lighting", "atmosphere",
        "time_of_day", "reference_asset_id", "approved",
    }
    fields = [(k, (int(bool(v)) if k == "approved" else v)) for k, v in updates.items() if k in allowed]
    if not fields:
        return None
    clause = ", ".join(f"{k} = ?" for k, _ in fields)
    vals = [v for _, v in fields] + [eid]
    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE environments SET {clause} WHERE id = ?", vals)
        row = conn.execute("SELECT * FROM environments WHERE id = ?", (eid,)).fetchone()
    return _row_to_dict(row)


# ---------------------------------------------------------------------------
# Scenes & Shots
# ---------------------------------------------------------------------------

def create_scene(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    sid = data.get("id") or _new_id("scene")
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO scenes (
                id, project_id, order_index, title, environment_id, summary, mood, sfx_preset
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                data["project_id"],
                int(data.get("order_index", 0)),
                data.get("title") or "Scene",
                data.get("environment_id"),
                data.get("summary") or "",
                data.get("mood") or "cinematic",
                data.get("sfx_preset") or "wind",
            ),
        )
        row = conn.execute("SELECT * FROM scenes WHERE id = ?", (sid,)).fetchone()
    return dict(row)


def list_scenes(project_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM scenes WHERE project_id = ? ORDER BY order_index ASC",
            (project_id,),
        ).fetchall()
    return _rows_to_list(rows)


def create_shot(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    shid = data.get("id") or _new_id("shot")
    char_ids = data.get("character_ids") or []
    char_json = data.get("character_ids_json") or json.dumps(char_ids)
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO shots (
                id, project_id, scene_id, order_index, duration_sec,
                camera_framing, camera_movement, character_ids_json, environment_id,
                action, lighting, visual_prompt, negative_prompt, dialogue_text,
                speaker_character_id, sfx_cue, storyboard_asset_id, storyboard_approved,
                video_asset_id, video_approved, voice_asset_id, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shid,
                data["project_id"],
                data["scene_id"],
                int(data.get("order_index", 0)),
                float(data.get("duration_sec") or 5.0),
                data.get("camera_framing") or "medium wide shot",
                data.get("camera_movement") or "zoom_in",
                char_json,
                data.get("environment_id"),
                data.get("action") or "",
                data.get("lighting") or "",
                data.get("visual_prompt") or "",
                data.get("negative_prompt") or "",
                data.get("dialogue_text") or "",
                data.get("speaker_character_id"),
                data.get("sfx_cue") or "",
                data.get("storyboard_asset_id"),
                int(bool(data.get("storyboard_approved", False))),
                data.get("video_asset_id"),
                int(bool(data.get("video_approved", False))),
                data.get("voice_asset_id"),
                data.get("status") or "planned",
            ),
        )
        row = conn.execute("SELECT * FROM shots WHERE id = ?", (shid,)).fetchone()
    return dict(row)


def list_shots(project_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM shots WHERE project_id = ? ORDER BY order_index ASC",
            (project_id,),
        ).fetchall()
    out = _rows_to_list(rows)
    for r in out:
        try:
            r["character_ids"] = json.loads(r.get("character_ids_json") or "[]")
        except Exception:
            r["character_ids"] = []
    return out


def get_shot(shot_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM shots WHERE id = ?", (shot_id,)).fetchone()
    d = _row_to_dict(row)
    if d:
        try:
            d["character_ids"] = json.loads(d.get("character_ids_json") or "[]")
        except Exception:
            d["character_ids"] = []
    return d


def update_shot(shot_id: str, updates: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    allowed = {
        "duration_sec", "camera_framing", "camera_movement", "character_ids_json",
        "environment_id", "action", "lighting", "visual_prompt", "negative_prompt",
        "dialogue_text", "speaker_character_id", "sfx_cue", "storyboard_asset_id",
        "storyboard_approved", "video_asset_id", "video_approved", "voice_asset_id",
        "status",
    }
    payload = dict(updates)
    if "character_ids" in payload:
        payload["character_ids_json"] = json.dumps(payload.pop("character_ids"))
    fields = []
    for k, v in payload.items():
        if k in allowed:
            if k in ("storyboard_approved", "video_approved"):
                v = int(bool(v))
            fields.append((k, v))
    if not fields:
        return get_shot(shot_id, db_path=db_path)
    clause = ", ".join(f"{k} = ?" for k, _ in fields)
    vals = [v for _, v in fields] + [shot_id]
    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE shots SET {clause} WHERE id = ?", vals)
    return get_shot(shot_id, db_path=db_path)


# ---------------------------------------------------------------------------
# Versioned Assets
# ---------------------------------------------------------------------------

def create_asset(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    aid = data.get("id") or _new_id("asset")
    now = time.time()
    project_id = data["project_id"]
    shot_id = data.get("shot_id")
    kind = data["kind"]
    with get_conn(db_path) as conn:
        if shot_id:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS mv FROM assets WHERE project_id = ? AND shot_id = ? AND kind = ?",
                (project_id, shot_id, kind),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS mv FROM assets WHERE project_id = ? AND shot_id IS NULL AND kind = ?",
                (project_id, kind),
            ).fetchone()
        next_ver = int(row["mv"]) + 1
        conn.execute(
            """
            INSERT INTO assets (
                id, project_id, shot_id, kind, version, file_path, url,
                model_key, params_json, qc_status, qc_report_json,
                approved, compute_sec, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                aid,
                project_id,
                shot_id,
                kind,
                next_ver,
                str(data["file_path"]),
                data.get("url"),
                data.get("model_key") or "",
                json.dumps(data.get("params") or {}),
                data.get("qc_status") or "pending",
                json.dumps(data.get("qc_report") or {}),
                int(bool(data.get("approved", False))),
                float(data.get("compute_sec") or 0.0),
                now,
            ),
        )
        created = conn.execute("SELECT * FROM assets WHERE id = ?", (aid,)).fetchone()
    return _hydrate_asset(dict(created))


def _hydrate_asset(d: Dict[str, Any]) -> Dict[str, Any]:
    for src, dst in (("params_json", "params"), ("qc_report_json", "qc_report")):
        try:
            d[dst] = json.loads(d.get(src) or "{}")
        except Exception:
            d[dst] = {}
    return d


def get_asset(aid: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (aid,)).fetchone()
    return _hydrate_asset(dict(row)) if row else None


def list_assets(project_id: str, kind: Optional[str] = None, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        if kind:
            rows = conn.execute(
                "SELECT * FROM assets WHERE project_id = ? AND kind = ? ORDER BY created_at DESC",
                (project_id, kind),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM assets WHERE project_id = ? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
    return [_hydrate_asset(dict(r)) for r in rows]


def update_asset(aid: str, updates: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    allowed = {"qc_status", "qc_report_json", "approved", "url"}
    payload = dict(updates)
    if "qc_report" in payload:
        payload["qc_report_json"] = json.dumps(payload.pop("qc_report"))
    fields = []
    for k, v in payload.items():
        if k in allowed:
            if k == "approved":
                v = int(bool(v))
            fields.append((k, v))
    if not fields:
        return get_asset(aid, db_path=db_path)
    clause = ", ".join(f"{k} = ?" for k, _ in fields)
    vals = [v for _, v in fields] + [aid]
    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE assets SET {clause} WHERE id = ?", vals)
    return get_asset(aid, db_path=db_path)


# ---------------------------------------------------------------------------
# Resumable Tasks
# ---------------------------------------------------------------------------

def create_task(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    tid = data.get("id") or _new_id("task")
    now = time.time()
    deps = data.get("depends_on") or []
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO tasks (
                id, project_id, shot_id, stage, task_type, title,
                depends_on_json, status, target_worker, model_key,
                payload_json, output_asset_id, attempts, max_retries,
                resumable, error_message, log_text, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tid,
                data["project_id"],
                data.get("shot_id"),
                data["stage"],
                data["task_type"],
                data.get("title") or data["stage"],
                json.dumps(deps),
                data.get("status") or "QUEUED",
                data.get("target_worker") or "local_cpu",
                data.get("model_key") or "",
                json.dumps(data.get("payload") or {}),
                data.get("output_asset_id"),
                int(data.get("attempts") or 0),
                int(data.get("max_retries") if data.get("max_retries") is not None else 2),
                int(bool(data.get("resumable", True))),
                data.get("error_message") or "",
                data.get("log_text") or "",
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone()
    return _hydrate_task(dict(row))


def _hydrate_task(d: Dict[str, Any]) -> Dict[str, Any]:
    try:
        d["depends_on"] = json.loads(d.get("depends_on_json") or "[]")
    except Exception:
        d["depends_on"] = []
    try:
        d["payload"] = json.loads(d.get("payload_json") or "{}")
    except Exception:
        d["payload"] = {}
    return d


def get_task(tid: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone()
    return _hydrate_task(dict(row)) if row else None


def list_tasks(project_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE project_id = ? ORDER BY created_at ASC",
            (project_id,),
        ).fetchall()
    return [_hydrate_task(dict(r)) for r in rows]


def update_task(tid: str, updates: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    allowed = {
        "status", "target_worker", "model_key", "payload_json", "output_asset_id",
        "attempts", "resumable", "error_message", "log_text", "updated_at",
    }
    payload = dict(updates)
    if "payload" in payload:
        payload["payload_json"] = json.dumps(payload.pop("payload"))
    payload["updated_at"] = time.time()
    fields = []
    for k, v in payload.items():
        if k in allowed:
            if k == "resumable":
                v = int(bool(v))
            fields.append((k, v))
    clause = ", ".join(f"{k} = ?" for k, _ in fields)
    vals = [v for _, v in fields] + [tid]
    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE tasks SET {clause} WHERE id = ?", vals)
    return get_task(tid, db_path=db_path)


# ---------------------------------------------------------------------------
# Timelines & Project Bundle
# ---------------------------------------------------------------------------

def save_timeline(project_id: str, timeline: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = time.time()
    raw = json.dumps(timeline, indent=2)
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO timelines (project_id, timeline_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(project_id) DO UPDATE SET
                timeline_json = excluded.timeline_json,
                updated_at = excluded.updated_at
            """,
            (project_id, raw, now),
        )
    return timeline


def get_timeline(project_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT timeline_json FROM timelines WHERE project_id = ?", (project_id,)).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["timeline_json"])
    except Exception:
        return None


def get_project_bundle(project_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    proj = get_project(project_id, db_path=db_path)
    if not proj:
        return None
    chars = list_characters(project_id, db_path=db_path)
    envs = list_environments(project_id, db_path=db_path)
    scenes = list_scenes(project_id, db_path=db_path)
    shots = list_shots(project_id, db_path=db_path)
    assets = list_assets(project_id, db_path=db_path)
    tasks = list_tasks(project_id, db_path=db_path)
    timeline = get_timeline(project_id, db_path=db_path)
    metrics = compute_project_metrics(project_id, assets=assets, tasks=tasks, shots=shots, chars=chars, envs=envs)
    return {
        "project": proj,
        "characters": chars,
        "environments": envs,
        "scenes": scenes,
        "shots": shots,
        "assets": assets,
        "tasks": tasks,
        "timeline": timeline,
        "metrics": metrics,
    }


def compute_project_metrics(
    project_id: str,
    assets: Optional[List[Dict[str, Any]]] = None,
    tasks: Optional[List[Dict[str, Any]]] = None,
    shots: Optional[List[Dict[str, Any]]] = None,
    chars: Optional[List[Dict[str, Any]]] = None,
    envs: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    assets = assets if assets is not None else list_assets(project_id)
    tasks = tasks if tasks is not None else list_tasks(project_id)
    shots = shots if shots is not None else list_shots(project_id)
    chars = chars if chars is not None else list_characters(project_id)
    envs = envs if envs is not None else list_environments(project_id)

    total_tasks = len(tasks)
    done_tasks = sum(1 for t in tasks if t["status"] == "COMPLETE")
    clean_tasks = sum(1 for t in tasks if t["status"] == "COMPLETE" and int(t.get("attempts") or 0) <= 1)
    retried_tasks = [t for t in tasks if int(t.get("attempts") or 0) > 1]
    recovered_tasks = sum(1 for t in retried_tasks if t["status"] == "COMPLETE")

    reused_shots = sum(1 for s in shots if (s.get("character_ids") or s.get("environment_id")))
    approved_assets = sum(1 for a in assets if a.get("approved"))
    total_compute_sec = round(sum(float(a.get("compute_sec") or 0.0) for a in assets), 2)

    storage_bytes = 0
    seen_paths: set[str] = set()
    for a in assets:
        p = Path(a["file_path"])
        key = str(p)
        if key not in seen_paths and p.exists():
            seen_paths.add(key)
            storage_bytes += p.stat().st_size

    return {
        "tasks_total": total_tasks,
        "tasks_complete": done_tasks,
        "pipeline_completion_rate": round((clean_tasks / total_tasks) * 100, 1) if total_tasks else 0.0,
        "recovery_rate": round((recovered_tasks / len(retried_tasks)) * 100, 1) if retried_tasks else 100.0,
        "asset_reuse_rate": round((reused_shots / len(shots)) * 100, 1) if shots else 0.0,
        "human_approval_rate": round((approved_assets / len(assets)) * 100, 1) if assets else 0.0,
        "local_compute_sec": total_compute_sec,
        "storage_mb": round(storage_bytes / (1024 ** 2), 2),
        "characters_count": len(chars),
        "environments_count": len(envs),
        "shots_count": len(shots),
        "paid_api_cost_usd": 0.0,
    }
