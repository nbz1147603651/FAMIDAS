"""Local project revisions and reproducible analysis records, backed by SQLite."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from .benchmark import benchmark
from .euro import design
from .midas import build_plan
from .model import build_model
from .source import import_project

ROOT = Path(__file__).resolve().parents[2]
STANDARDS = {"EUROCODE", "AASHTO", "CHINA"}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Workspace:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.db = self.directory / "workspace.sqlite3"
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, filename TEXT NOT NULL, name TEXT NOT NULL,
                    created TEXT NOT NULL, raw BLOB NOT NULL, overrides TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, project TEXT NOT NULL, standard TEXT NOT NULL,
                    status TEXT NOT NULL, created TEXT NOT NULL, message TEXT, result TEXT
                );
                CREATE INDEX IF NOT EXISTS project_runs ON runs(project, standard, created);
            """)
            db.execute("UPDATE runs SET status='interrupted',message=? WHERE status='running'",
                       ("服务已中断，请检查 Civil NX 中的当前模型及本次输出目录。",))
        self.samples = {"demo": ROOT / "examples/demo.json"}
        examples = Path(os.getenv("FAMIDAS_DESIGNER_EXAMPLES",
                        "D:/Program Files/Tonghao/方案设计师V2026企业版/Example"))
        if examples.is_dir():
            for path in sorted(examples.glob("**/2 静力计算/*.json")):
                key = hashlib.sha256(str(path).encode()).hexdigest()[:12]
                self.samples[key] = path
        self.demo_id = self.add_sample("demo")

    def connect(self):
        db = sqlite3.connect(self.db, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    def add_sample(self, key):
        if key not in self.samples:
            raise KeyError("找不到该示例")
        path = self.samples[key]
        return self.add(path.name, path.read_bytes())

    def add(self, filename, raw, overrides=None):
        overrides = overrides or {}
        profile = json.dumps(overrides, ensure_ascii=False, sort_keys=True, allow_nan=False)
        digest = hashlib.sha256(filename.encode()+b"\0"+raw+b"\0"+profile.encode()).hexdigest()
        with closing(self.connect()) as db, db:
            if not db.execute("SELECT 1 FROM projects WHERE id=?", (digest,)).fetchone():
                project = import_project(filename, raw)
                project.update(overrides)
                build_model(project)
                db.execute("INSERT OR IGNORE INTO projects VALUES(?,?,?,?,?,?)",
                           (digest,filename,project["name"],timestamp(),raw,profile))
        return digest

    def catalog(self):
        with closing(self.connect()) as db:
            projects = [dict(row) for row in db.execute(
                "SELECT id,filename,name,created FROM projects ORDER BY created DESC, rowid DESC")]
        return dict(projects=projects, defaultId=self.demo_id, samples=[
            dict(key=k, name="内置三跨连续梁" if k=="demo" else p.stem,
                 source="方案迈大师示例" if k=="demo" else "方案设计师 V2026 · 安装实例")
            for k,p in self.samples.items()])

    def record(self, key):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM projects WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError("项目不存在")
        return row

    @lru_cache(maxsize=5)
    def prepare(self, key, standard):
        if standard not in STANDARDS:
            raise ValueError("未知规范")
        row = self.record(key)
        project = import_project(row["filename"], row["raw"])
        project.update(json.loads(row["overrides"]))
        model = build_model(project)
        rules = design(project, model, standard=standard)
        plan = build_plan(project, model, rules)
        plan["blockers"] = list(dict.fromkeys([*project.get("issues",[]), *model.get("issues",[]),
                                              *rules["errors"], *plan["blockers"]]))
        reference = benchmark(project, model, rules)
        return project,model,rules,plan,reference

    def latest(self, key, standard):
        with closing(self.connect()) as db:
            row = db.execute("""SELECT * FROM runs WHERE project=? AND standard=?
                             ORDER BY created DESC, rowid DESC LIMIT 1""", (key,standard)).fetchone()
        return dict(row) if row else None

    def analysis(self, key, standard):
        project,model,rules,plan,reference = self.prepare(key,standard)
        run = self.latest(key,standard)
        results = {}
        if run:
            payload = run.pop("result", None)
            if run["status"] == "complete" and payload:
                results = json.loads(payload)
                rules = design(project,model,results,standard=standard)
        if reference:
            results = {**results, "benchmark":reference}
        return project,model,rules,plan,results,run

    def start_run(self, key, standard):
        uid = uuid.uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                       (uid,key,standard,"running",timestamp(),None,None))
        return uid

    def finish_run(self, uid, result=None, error=None):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE runs SET status=?,message=?,result=? WHERE id=?",
                       ("failed" if error else "complete",error,
                        json.dumps(result,ensure_ascii=False,default=str,allow_nan=False) if result else None,uid))
