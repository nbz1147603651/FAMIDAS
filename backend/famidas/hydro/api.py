"""HTTP surface of the hydrology module (routes under ``/api/hydro``).

The structural workbench keeps its own routes; this module only adds a new
namespace. Large inputs (DEM, bridge tables) are referenced by local path
because the workbench caps request bodies at 32 MiB.
"""
from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
from pathlib import Path

from .contracts import (ContractError, default_project, dump_json, load_json, normalise_bridges,
                        read_csv_rows, validate_bridges, validate_project)
from .envprobe import probe_cached
from .layout import STAGES, HydroPaths
from .pipeline import Pipeline, load_default_stages
from .store import HydroStore

ROOT = Path(__file__).resolve().parents[3]


def default_root():
    """Where runs live. Defaults to ``<repo>/hydro_workspace``."""
    return Path(os.getenv("FAMIDAS_HYDRO_DIR", str(ROOT / "hydro_workspace")))


def _merge(base, incoming):
    """Recursive dict merge that keeps defaults for keys the caller omitted."""
    if not isinstance(incoming, dict):
        return base
    out = dict(base)
    for key, value in incoming.items():
        out[key] = _merge(base.get(key), value) if isinstance(value, dict) and isinstance(base.get(key), dict) else value
    return out


class HydroService:
    """Owns paths, storage, environment probe and pipeline for the HTTP layer."""

    def __init__(self, root=None):
        self.paths = HydroPaths(root or default_root())
        self.paths.ensure()
        self.store = HydroStore(self.paths.database)
        self._env = None
        self._pipeline = None
        self.stage_errors: dict[str, str] = {}

    @property
    def env(self):
        if self._env is None:
            self._env = probe_cached(self.paths)
        return self._env

    def refresh_env(self):
        self._env = probe_cached(self.paths, refresh=True)
        self._pipeline = None
        return self._env

    @property
    def pipeline(self):
        if self._pipeline is None:
            stages, errors = load_default_stages()
            self.stage_errors = errors
            self._pipeline = Pipeline(self.paths, self.env, self.store, stages)
        return self._pipeline

    def stage_info(self):
        pipeline = self.pipeline
        return {"order": list(STAGES), "available": pipeline.available(),
                "missing": pipeline.missing_stages(), "errors": dict(self.stage_errors)}

    # ------------------------------------------------------------------ projects
    def create_project(self, payload):
        config = _merge(default_project(), payload.get("config") or {})
        text = payload.get("bridges_csv")
        if text:
            try:
                rows = list(csv.DictReader(io.StringIO(text)))
            except csv.Error as exc:
                raise ContractError(f"桥位 CSV 无法解析：{exc}") from exc
            config["bridges"] = normalise_bridges(rows, default_crs=config.get("crs"))
            config["bridges_file"] = None
        errors = validate_project(config)
        for item in config.get("dem_inputs") or []:
            if not Path(str(item)).is_file():
                errors.append(f"DEM 文件不存在：{item}")
        if config.get("bridges"):
            errors += validate_bridges(config["bridges"])
        elif config.get("bridges_file"):
            source = Path(str(config["bridges_file"]))
            if not source.is_file():
                errors.append(f"桥位文件不存在：{source}")
            else:
                try:
                    rows = normalise_bridges(read_csv_rows(source), default_crs=config.get("crs"))
                except ContractError as exc:
                    errors.append(str(exc))
                else:
                    errors += validate_bridges(rows)
        if errors:
            raise ContractError("项目配置不满足要求：" + "；".join(errors[:12]))
        project_id = config["project_id"]
        self.store.save_project(project_id, config.get("name") or project_id, config)
        dump_json(self.paths.project_file(project_id), config)
        return {"id": project_id}

    def project(self, project_id):
        data = self.store.project(project_id)
        runs = self.store.runs(project_id)
        return {**data, "runs": [{k: row[k] for k in ("id", "status", "created", "ended", "message")}
                                 for row in runs]}

    # ---------------------------------------------------------------------- runs
    def start_run(self, project_id, payload):
        stop_after = payload.get("stop_after") or None
        if stop_after and stop_after not in STAGES:
            raise ValueError(f"未知阶段：{stop_after}")
        return self.pipeline.start(project_id, stop_after=stop_after)

    def run_file(self, run_id, stage, name):
        self.store.run(run_id)
        path = self.paths.run(run_id).stage_file(stage, name)
        if not path.is_file():
            raise KeyError("文件不存在")
        return path

    def results(self, run_id):
        """The numbers of a run, assembled from the artefacts the report uses.

        Everything comes from ``S12_summarise/report_payload.json`` (the single
        source of the report's numbers) plus the release files, so the page can
        never show a value the report does not contain.
        """
        self.store.run(run_id)
        layout = self.paths.run(run_id)
        payload_path = layout.stage_file("S12_summarise", "report_payload.json")
        if not payload_path.is_file():
            return {"available": False, "run_id": run_id,
                    "reason": "S12 统计与表格尚未完成，因此还没有可展示的结果"}
        payload = load_json(payload_path)
        report = layout.stage_file("S14_report", "report.pdf")
        return {
            "available": True,
            "run_id": run_id,
            "meta": payload.get("meta", {}),
            "counts": payload.get("counts", {}),
            "notes": payload.get("notes", []),
            "scenarios": payload.get("scenarios", []),
            "bridges": payload.get("bridges", []),
            "statistics": payload.get("statistics", []),
            "envelopes": payload.get("envelopes", []),
            "area_audit": payload.get("area_audit", []),
            "manual_gates": payload.get("manual_gates", []),
            "stage_checks": payload.get("stage_checks", []),
            # S11's QA layers: the page lists their pending items next to S12's,
            # so the "待核定" count and the listed items always agree.
            "qa": payload.get("qa", {}),
            "figures": payload.get("figures", []),
            "qa_summary": self._optional_json(layout, "S15_release", "qa_summary.json"),
            "release": self._optional_json(layout, "S15_release", "release_manifest.json"),
            "report": {"exists": report.is_file(),
                       "bytes": report.stat().st_size if report.is_file() else 0},
        }

    @staticmethod
    def _optional_json(layout, stage, name):
        path = layout.stage_file(stage, name)
        if not path.is_file():
            return None
        try:
            return load_json(path)
        except ContractError:
            return None


def _json_body(handler):
    length = int(handler.headers.get("Content-Length", "0"))
    return json.loads(handler.body()) if length else {}


def handle(handler, method, path, query):
    """Dispatch ``/api/hydro/...``. ``path`` excludes the ``hydro`` prefix."""
    service = handler.server.hydro
    if path == ["env"] and method == "GET":
        return handler.send_json({**service.env.as_dict(), "stages": service.stage_info()})
    if path == ["env"] and method == "POST":
        return handler.send_json({**service.refresh_env().as_dict(), "stages": service.stage_info()})

    if path == ["projects"]:
        if method == "GET":
            return handler.send_json({"projects": service.store.projects()})
        if method == "POST":
            return handler.send_json(service.create_project(_json_body(handler)), 201)
        raise KeyError("接口不存在")
    if len(path) == 2 and path[0] == "projects" and method == "GET":
        return handler.send_json(service.project(path[1]))
    if len(path) == 2 and path[0] == "projects" and method == "DELETE":
        return handler.send_json(service.pipeline.delete_project(path[1]))
    if len(path) == 3 and path[0] == "projects" and path[2] == "run" and method == "POST":
        return handler.send_json(service.start_run(path[1], _json_body(handler)), 202)

    if path[:1] == ["runs"] and len(path) >= 2:
        run_id, rest = path[1], path[2:]
        pipeline = service.pipeline
        if not rest and method == "GET":
            return handler.send_json(pipeline.status(run_id))
        if not rest and method == "DELETE":
            return handler.send_json(pipeline.delete_run(run_id))
        if rest == ["resume"] and method == "POST":
            return handler.send_json(pipeline.resume(run_id), 202)
        if rest == ["cancel"] and method == "POST":
            return handler.send_json(pipeline.cancel(run_id), 202)
        if rest == ["results"] and method == "GET":
            return handler.send_json(service.results(run_id))
        if rest == ["rerun"] and method == "POST":
            return handler.send_json(pipeline.rerun(run_id, _json_body(handler).get("stage")), 202)
        if rest == ["acknowledge"] and method == "POST":
            body = _json_body(handler)
            return handler.send_json(pipeline.acknowledge(run_id, body.get("stage"),
                                                          str(body.get("note", ""))))
        if len(rest) == 2 and rest[0] == "manifest" and method == "GET":
            return handler.send_json(pipeline.manifest(run_id, rest[1]))
        if len(rest) == 2 and rest[0] == "release" and method == "GET":
            return handler.send_json(json.loads(service.run_file(run_id, "S15_release",
                                                                "release_manifest.json").read_bytes()))
        if len(rest) >= 3 and rest[0] == "file" and method == "GET":
            target = service.run_file(run_id, rest[1], "/".join(rest[2:]))
            kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            return handler.send_file(target, kind,
                                     filename=target.name if query.get("download") else None)
        if rest == ["report.pdf"] and method == "GET":
            target = service.run_file(run_id, "S14_report", "report.pdf")
            return handler.send_file(target, "application/pdf",
                                     filename=f"hydro-{run_id}.pdf" if query.get("download") else None)
    raise KeyError("接口不存在")
