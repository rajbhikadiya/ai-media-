"""
SQLite persistence layer for AI Media Studio.
Stores projects, characters, environments, scenes, shots, versioned assets,
resumable tasks, and editable timelines across application restarts.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from backend.config import DB_PATH

_INIT_LOCK = threading.Lock()
_INITIALIZED_PATHS: set[str] = set()

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    brief TEXT NOT NULL,
    script_text TEXT NOT NULL DEFAULT '',
    project_type TEXT NOT NULL DEFAULT 'short_film',
    target_duration_sec REAL NOT NULL DEFAULT 24.0,
    language TEXT NOT NULL DEFAULT 'en',
    aspect_ratio TEXT NOT NULL DEFAULT '16:9',
    width INTEGER NOT NULL DEFAULT 1280,
    height INTEGER NOT NULL DEFAULT 720,
    style TEXT NOT NULL DEFAULT 'cinema',
    video_backend TEXT NOT NULL DEFAULT 'local_cinema',
    tts_engine TEXT NOT NULL DEFAULT 'auto',
    music_prompt TEXT NOT NULL DEFAULT '',
    sfx_mode TEXT NOT NULL DEFAULT 'dsp',
    sfx_value TEXT NOT NULL DEFAULT 'wind',
    transition TEXT NOT NULL DEFAULT 'dissolve',
    transition_dur REAL NOT NULL DEFAULT 0.6,
    studio_mode TEXT NOT NULL DEFAULT 'creator',
    status TEXT NOT NULL DEFAULT 'draft',
    final_asset_id TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS characters (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'character',
    appearance TEXT NOT NULL DEFAULT '',
    clothing TEXT NOT NULL DEFAULT '',
    distinguishing_features TEXT NOT NULL DEFAULT '',
    voice_id TEXT,
    tts_engine TEXT NOT NULL DEFAULT 'auto',
    reference_asset_id TEXT,
    approved INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS environments (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    palette TEXT NOT NULL DEFAULT '',
    lighting TEXT NOT NULL DEFAULT '',
    atmosphere TEXT NOT NULL DEFAULT '',
    time_of_day TEXT NOT NULL DEFAULT 'golden hour',
    reference_asset_id TEXT,
    approved INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS scenes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL,
    title TEXT NOT NULL,
    environment_id TEXT,
    summary TEXT NOT NULL DEFAULT '',
    mood TEXT NOT NULL DEFAULT 'cinematic',
    sfx_preset TEXT NOT NULL DEFAULT 'wind'
);

CREATE TABLE IF NOT EXISTS shots (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    scene_id TEXT NOT NULL REFERENCES scenes(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL,
    duration_sec REAL NOT NULL DEFAULT 5.0,
    camera_framing TEXT NOT NULL DEFAULT 'medium wide shot',
    camera_movement TEXT NOT NULL DEFAULT 'zoom_in',
    character_ids_json TEXT NOT NULL DEFAULT '[]',
    environment_id TEXT,
    action TEXT NOT NULL DEFAULT '',
    lighting TEXT NOT NULL DEFAULT '',
    visual_prompt TEXT NOT NULL DEFAULT '',
    negative_prompt TEXT NOT NULL DEFAULT '',
    dialogue_text TEXT NOT NULL DEFAULT '',
    speaker_character_id TEXT,
    sfx_cue TEXT NOT NULL DEFAULT '',
    storyboard_asset_id TEXT,
    storyboard_approved INTEGER NOT NULL DEFAULT 0,
    video_asset_id TEXT,
    video_approved INTEGER NOT NULL DEFAULT 0,
    voice_asset_id TEXT,
    status TEXT NOT NULL DEFAULT 'planned'
);

CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    shot_id TEXT,
    kind TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    file_path TEXT NOT NULL,
    url TEXT,
    model_key TEXT NOT NULL DEFAULT '',
    params_json TEXT NOT NULL DEFAULT '{}',
    qc_status TEXT NOT NULL DEFAULT 'pending',
    qc_report_json TEXT NOT NULL DEFAULT '{}',
    approved INTEGER NOT NULL DEFAULT 0,
    compute_sec REAL NOT NULL DEFAULT 0.0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    shot_id TEXT,
    stage TEXT NOT NULL,
    task_type TEXT NOT NULL,
    title TEXT NOT NULL,
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'QUEUED',
    target_worker TEXT NOT NULL DEFAULT 'local_cpu',
    model_key TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    output_asset_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 2,
    resumable INTEGER NOT NULL DEFAULT 1,
    error_message TEXT NOT NULL DEFAULT '',
    log_text TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS timelines (
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    timeline_json TEXT NOT NULL,
    updated_at REAL NOT NULL
);
"""


def init_db(db_path: Optional[Path] = None) -> Path:
    target = Path(db_path or DB_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    key = str(target.resolve())
    with _INIT_LOCK:
        conn = sqlite3.connect(key, timeout=30.0, check_same_thread=False)
        try:
            conn.executescript(SCHEMA_SQL)
            # Recover any tasks orphaned in RUNNING state after an unexpected restart
            conn.execute(
                """
                UPDATE tasks
                SET status = 'FAILED',
                    error_message = CASE
                        WHEN error_message = '' THEN 'Interrupted by application restart (resumable).'
                        ELSE error_message
                    END,
                    resumable = 1,
                    updated_at = ?
                WHERE status = 'RUNNING'
                """,
                (time.time(),),
            )
            conn.commit()
        finally:
            conn.close()
        _INITIALIZED_PATHS.add(key)
    return target


@contextmanager
def get_conn(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    target = Path(db_path or DB_PATH)
    key = str(target.resolve())
    if key not in _INITIALIZED_PATHS:
        init_db(target)
    conn = sqlite3.connect(key, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
