"""SQLite storage for hydrology projects and runs.

Separate database file from the structural workbench so the two modules can be
backed up, reset and reasoned about independently.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class HydroStore:
    def __init__(self, database):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL,
                    updated TEXT NOT NULL, config TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, project TEXT NOT NULL, status TEXT NOT NULL,
                    created TEXT NOT NULL, ended TEXT, message TEXT, stages TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS hydro_runs_by_project ON runs(project, created);
            """)
            db.execute("UPDATE runs SET status='interrupted', message=? WHERE status='running'",
                       ("服务已中断，可从中断的阶段继续。",))

    def connect(self):
        db = sqlite3.connect(self.database, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    # ------------------------------------------------------------------ projects
    def save_project(self, project_id, name, config):
        now = timestamp()
        payload = json.dumps(config, ensure_ascii=False, sort_keys=True, allow_nan=False)
        with closing(self.connect()) as db, db:
            db.execute("""INSERT INTO projects(id,name,created,updated,config) VALUES(?,?,?,?,?)
                          ON CONFLICT(id) DO UPDATE SET name=excluded.name, updated=excluded.updated,
                          config=excluded.config""", (project_id, name, now, now, payload))
        return project_id

    def project(self, project_id):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise KeyError("水文项目不存在")
        data = dict(row)
        data["config"] = json.loads(data["config"])
        return data

    def projects(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id,name,created,updated FROM projects ORDER BY updated DESC").fetchall()
        return [dict(row) for row in rows]

    def delete_project(self, project_id):
        with closing(self.connect()) as db, db:
            cursor = db.execute("DELETE FROM projects WHERE id=?", (project_id,))
        return cursor.rowcount > 0

    # ---------------------------------------------------------------------- runs
    def create_run(self, run_id, project_id, stages):
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO runs(id,project,status,created,ended,message,stages) VALUES(?,?,?,?,?,?,?)",
                       (run_id, project_id, "running", timestamp(), None, None,
                        json.dumps(stages, ensure_ascii=False)))
        return run_id

    def update_run(self, run_id, **fields):
        if not fields:
            return
        columns = ", ".join(f"{key}=?" for key in fields)
        values = [json.dumps(value, ensure_ascii=False) if key == "stages" else value
                  for key, value in fields.items()]
        with closing(self.connect()) as db, db:
            db.execute(f"UPDATE runs SET {columns} WHERE id=?", (*values, run_id))

    def run(self, run_id):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError("水文运行不存在")
        data = dict(row)
        data["stages"] = json.loads(data["stages"])
        return data

    def runs(self, project_id=None):
        with closing(self.connect()) as db:
            if project_id:
                rows = db.execute("SELECT * FROM runs WHERE project=? ORDER BY created DESC",
                                  (project_id,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM runs ORDER BY created DESC").fetchall()
        result = []
        for row in rows:
            data = dict(row)
            data["stages"] = json.loads(data["stages"])
            result.append(data)
        return result

    def delete_run(self, run_id):
        with closing(self.connect()) as db, db:
            cursor = db.execute("DELETE FROM runs WHERE id=?", (run_id,))
        return cursor.rowcount > 0
