"""Stage orchestration: dependency order, cache keys, review gates, resumability.

Rules that the rest of the module relies on:

* A stage runs only when every stage it declares as a dependency is satisfied.
* A stage is reused only when its cache key (plan + input digests + tool
  versions) is unchanged and its outputs are still on disk.
* A failed stage stops the run. Old products are never substituted for a new
  result.
* A stage with ``stop_on_review`` halts the run until a human acknowledges it.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import sys
import threading
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .contracts import Check, ContractError, dump_json, file_record, load_json, worst_status
from .envprobe import Environment
from .layout import STAGES, HydroPaths, RunLayout
from .processes import terminate_all
from .stage import Stage, StageContext
from .store import HydroStore

SATISFIED = ("complete", "reused")
#: A stage may depend on an upstream stage that only carries review notes; the
#: run itself is then marked ``needs_review`` so nothing is presented as final.
PROVISIONAL = ("needs_review",)

#: File types whose content decides how a stage computes its result. ``.tpl``
#: covers the HEC-HMS component templates: editing one of them changes the
#: project that is written, so a cached result must not survive it.
_IMPL_SUFFIXES = (".py", ".j2", ".json", ".tex", ".tpl")


def _implementation_digest(stage):
    """SHA-256 of the package that implements ``stage``.

    A result is only reused when the code that produced it is unchanged.
    Without this, an upgraded stage would silently keep serving numbers that the
    previous version computed, and its newer checks would never run.
    """
    module = sys.modules.get(type(stage).__module__)
    source = getattr(module, "__file__", None)
    if not source:
        return ""
    root = Path(source).resolve().parent
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in _IMPL_SUFFIXES or "__pycache__" in path.parts:
            continue
        digest.update(str(path.relative_to(root)).encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Pipeline:
    """Runs the registered stages for one project run at a time."""

    def __init__(self, paths: HydroPaths, env: Environment, store: HydroStore | None = None,
                 stages=None):
        self.paths = paths
        self.env = env
        self.store = store or HydroStore(paths.database)
        self.stages: dict[str, Stage] = {}
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._active: str | None = None
        self._impl_digests: dict[str, str] = {}
        for stage in stages or ():
            self.register(stage)

    # ------------------------------------------------------------------ registry
    def register(self, stage: Stage):
        if stage.name not in STAGES:
            raise ValueError(f"未知阶段名：{stage.name}")
        self.stages[stage.name] = stage
        return stage

    def available(self):
        return [name for name in STAGES if name in self.stages]

    def missing_stages(self):
        return [name for name in STAGES if name not in self.stages]

    # -------------------------------------------------------------------- public
    def start(self, project_id, stop_after=None, background=True):
        """Create a run and execute it from the first stage."""
        if stop_after is not None and stop_after not in STAGES:
            raise ValueError(f"未知阶段：{stop_after}")
        project = self.store.project(project_id)
        self._require_free()
        run_id = uuid.uuid4().hex[:16]
        states = {name: {"status": "pending"} for name in STAGES if name in self.stages}
        self.paths.run(run_id).ensure_run()
        self.store.create_run(run_id, project["id"], states)
        return self._launch(run_id, None, stop_after, background)

    def resume(self, run_id, background=True):
        """Continue a run from the first stage that is not satisfied."""
        run = self.store.run(run_id)
        self._require_free()
        states = run["stages"]
        pending = [name for name in STAGES if name in self.stages and self._is_pending(states, name)]
        if not pending:
            return {"run_id": run_id, "status": run["status"], "message": "没有需要继续的阶段"}
        return self._launch(run_id, None, None, background)

    @staticmethod
    def _is_pending(states, name):
        state = states.get(name, {})
        status = state.get("status")
        if status in SATISFIED:
            return False
        # A non-blocking review note is a finished stage with a flag on it.
        return not (status in PROVISIONAL and not state.get("blocking"))

    def rerun(self, run_id, stage, background=True):
        """Recompute ``stage`` and everything downstream of it."""
        if stage not in STAGES:
            raise ValueError(f"未知阶段：{stage}")
        if stage not in self.stages:
            raise ValueError(f"阶段 {stage} 尚未实现，无法重跑")
        run = self.store.run(run_id)
        self._require_free()
        states = run["stages"]
        layout = self.paths.run(run_id)
        for name in STAGES[STAGES.index(stage):]:
            if name in states:
                states[name] = {"status": "pending"}
            directory = layout.stage_dir(name)
            if directory.is_dir():
                for path in sorted(directory.rglob("*"), reverse=True):
                    if path.is_file():
                        path.unlink()
        self.store.update_run(run_id, stages=states, status="running", message=None, ended=None)
        return self._launch(run_id, stage, None, background)

    def acknowledge(self, run_id, stage, note=""):
        """Record a human decision on a stage that stopped for review."""
        run = self.store.run(run_id)
        state = run["stages"].get(stage)
        if not state or state.get("status") != "needs_review":
            raise ValueError("该阶段当前不处于待核定状态")
        layout = self.paths.run(run_id)
        manifest = load_json(layout.manifest_path(stage))
        dump_json(layout.stage_file(stage, "review_ack.json"),
                  {"stage": stage, "cache_key": manifest.get("cache_key"), "note": note,
                   "acknowledged_at": _now()})
        state.update(status="complete", blocking=False, acknowledged=True,
                     message="已核定：" + (note or "（无说明）"), updated=_now())
        self.store.update_run(run_id, stages=run["stages"])
        return {"run_id": run_id, "stage": stage, "status": "acknowledged"}

    def cancel(self, run_id):
        """Ask the run that is executing right now to stop.

        The child processes of the running stage are terminated and the run ends
        as ``interrupted``; it can be continued later from the first stage that is
        not satisfied. A run that is not executing cannot be cancelled.
        """
        self.store.run(run_id)
        if self._active != run_id:
            raise ValueError("该运行当前没有在执行")
        self._cancel.set()
        stopped = terminate_all()
        return {"run_id": run_id, "status": "stopping", "stopped_processes": stopped}

    def delete_run(self, run_id):
        """Remove a run and everything it wrote. Refuses while it is executing."""
        run = self.store.run(run_id)
        if self._active == run_id:
            raise ValueError("该运行正在执行，请先停止")
        layout = self.paths.run(run_id)
        if layout.run_dir.is_dir():
            shutil.rmtree(layout.run_dir)
        self.store.delete_run(run_id)
        return {"run_id": run_id, "deleted": True, "project": run["project"]}

    def delete_project(self, project_id):
        """Remove a project. Its runs must be removed first."""
        self.store.project(project_id)
        runs = self.store.runs(project_id)
        if runs:
            raise ValueError(f"该项目还有 {len(runs)} 次运行，请先删除这些运行")
        directory = self.paths.project_dir(project_id)
        if directory.is_dir():
            shutil.rmtree(directory)
        self.store.delete_project(project_id)
        return {"id": project_id, "deleted": True}

    def status(self, run_id):
        run = self.store.run(run_id)
        layout = self.paths.run(run_id)
        stages = []
        for name in STAGES:
            state = run["stages"].get(name)
            if not state:
                continue
            entry = {"stage": name, **state}
            manifest_path = layout.manifest_path(name)
            if manifest_path.is_file():
                try:
                    manifest = load_json(manifest_path)
                    entry["checks"] = manifest.get("checks", [])
                    entry["outputs"] = [item.get("path") for item in manifest.get("outputs", [])]
                    entry["reused"] = manifest.get("reused", False)
                    entry["tool_versions"] = manifest.get("tool_versions", {})
                except ContractError:
                    entry["checks"] = []
            stages.append(entry)
        return {"run_id": run_id, "project": run["project"], "status": run["status"],
                "created": run["created"], "ended": run["ended"], "message": run["message"],
                "stages": stages, "available": self.available(), "missing": self.missing_stages()}

    def manifest(self, run_id, stage):
        return load_json(self.paths.run(run_id).manifest_path(stage))

    # ------------------------------------------------------------------ internals
    def _require_free(self):
        if self._lock.locked():
            raise ValueError("另一项水文分析正在运行，请等待其结束")

    def _launch(self, run_id, from_stage, stop_after, background):
        if not background:
            self._execute(run_id, from_stage, stop_after)
            return {"run_id": run_id, "status": self.store.run(run_id)["status"]}
        thread = threading.Thread(target=self._execute, args=(run_id, from_stage, stop_after),
                                  name=f"hydro-{run_id}", daemon=True)
        thread.start()
        return {"run_id": run_id, "status": "running"}

    def _execute(self, run_id, from_stage, stop_after):
        with self._lock:
            self._active = run_id
            self._cancel.clear()
            try:
                self._run_stages(run_id, from_stage, stop_after)
            finally:
                self._active = None
                self._cancel.clear()

    def _run_stages(self, run_id, from_stage, stop_after):
        run = self.store.run(run_id)
        project = self.store.project(run["project"])
        config = project["config"]
        layout = self.paths.run(run_id)
        layout.ensure_run()
        states = run["stages"]
        order = [name for name in STAGES if name in self.stages]
        if from_stage:
            order = order[order.index(from_stage):]
        if stop_after and stop_after in order:
            order = order[:order.index(stop_after) + 1]
        missing = self.env.missing_for(order)
        if missing:
            self._finish(run_id, "failed", "环境不满足：" + "；".join(missing))
            return
        if not order:
            # Nothing was executed: never report that as a finished analysis.
            self._finish(run_id, "blocked", "没有可执行的阶段：该阶段的实现尚未注册")
            return
        final = "complete"
        for name in order:
            if self._cancel.is_set():
                self._stop(run_id, states)
                return
            stage = self.stages[name]
            state = states.setdefault(name, {"status": "pending"})
            blocked = [dep for dep in stage.depends_on
                       if states.get(dep, {}).get("status") not in SATISFIED + PROVISIONAL]
            if blocked:
                self._set(run_id, states, name, "pending",
                          "等待上游阶段：" + "、".join(blocked))
                self._finish(run_id, "needs_data", f"阶段 {name} 缺少上游成果：{'、'.join(blocked)}")
                return
            ctx = StageContext(layout=layout, config=config, env=self.env,
                               project_id=project["id"], stage=name)
            previous = state.get("status")
            if previous in PROVISIONAL:
                final = "needs_review"
                if state.get("blocking"):
                    self._finish(run_id, "needs_review", f"阶段 {name} 等待人工核定")
                    return
                continue  # finished with review notes; keep the flag, do not recompute
            try:
                plan = stage.plan(ctx)
                key = self._cache_key(stage, ctx, plan)
            except Exception as exc:  # noqa: BLE001 - reported as a stage failure
                self._fail(run_id, states, name, ctx, f"阶段准备失败：{exc}", None)
                return
            state["cache_key"] = key
            if previous in SATISFIED and self._reusable(stage, ctx, key):
                self._set(run_id, states, name, "reused", "输入未变化，复用已有成果")
                continue
            self._set(run_id, states, name, "running", None)
            started = _now()
            try:
                ctx.dir.mkdir(parents=True, exist_ok=True)
                stage.run(ctx)
                checks = list(stage.verify(ctx) or ())
            except Exception as exc:  # noqa: BLE001 - a stage failure must not kill the server
                if self._cancel.is_set():
                    self._stop(run_id, states, name, started=started, key=key)
                    return
                detail = f"{type(exc).__name__}: {exc}"
                ctx.log("阶段失败：%s\n%s", detail, traceback.format_exc())
                self._fail(run_id, states, name, ctx, detail, key, started=started)
                return
            worst = worst_status(checks)
            acknowledged = self._acknowledged(ctx, key)
            if worst == "fail":
                self._write_manifest(ctx, stage, plan, key, started, checks, status="failed")
                self._set(run_id, states, name, "failed",
                          "检查未通过：" + "；".join(c.id for c in checks if c.status == "fail"))
                self._finish(run_id, "failed", f"阶段 {name} 检查未通过")
                return
            if worst == "needs_review" and stage.stop_on_review and not acknowledged:
                self._write_manifest(ctx, stage, plan, key, started, checks, status="needs_review")
                self._set(run_id, states, name, "needs_review",
                          "需要人工核定：" + "；".join(c.id for c in checks
                                                   if c.status == "needs_review"),
                          blocking=True)
                self._finish(run_id, "needs_review", f"阶段 {name} 等待人工核定")
                return
            status = "needs_review" if worst == "needs_review" else "complete"
            self._write_manifest(ctx, stage, plan, key, started, checks, status=status)
            message = None
            if status == "needs_review":
                message = "存在待核定项：" + "；".join(c.id for c in checks
                                                if c.status == "needs_review")
                final = "needs_review"
            self._set(run_id, states, name, status, message, blocking=False)
        note = None
        if stop_after and len(order) < len([n for n in STAGES if n in self.stages]):
            note = f"已按请求执行到 {stop_after}，其后的阶段未执行"
        self._finish(run_id, final, note)

    def _cache_key(self, stage, ctx, plan):
        inputs = []
        for path in stage.input_files(ctx) if hasattr(stage, "input_files") else ():
            inputs.append(file_record(path, base=ctx.layout.run_dir))
        module = type(stage).__module__
        if module not in self._impl_digests:
            self._impl_digests[module] = _implementation_digest(stage)
        payload = {"stage": stage.name, "plan": plan, "inputs": inputs,
                   "env": self.env.fingerprint(), "impl": self._impl_digests[module]}
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _reusable(self, stage, ctx, key):
        path = ctx.layout.manifest_path(stage.name)
        if not path.is_file():
            return False
        try:
            manifest = load_json(path)
        except ContractError:
            return False
        if manifest.get("cache_key") != key:
            return False
        status = manifest.get("status")
        if status == "failed":
            return False
        if status == "needs_review" and not self._acknowledged(ctx, key):
            return False
        return all((ctx.dir / name).exists() for name in stage.outputs)

    def _acknowledged(self, ctx, key):
        path = ctx.dir / "review_ack.json"
        if not path.is_file():
            return False
        try:
            return load_json(path).get("cache_key") == key
        except ContractError:
            return False

    def _write_manifest(self, ctx, stage, plan, key, started, checks, status):
        outputs = []
        if ctx.dir.is_dir():
            for path in sorted(ctx.dir.rglob("*")):
                if path.is_file() and path.name != "review_ack.json":
                    record = file_record(path, base=ctx.dir)
                    record["path"] = str(path.relative_to(ctx.dir)).replace("\\", "/")
                    outputs.append(record)
        manifest = {
            "stage": stage.name,
            "run_id": ctx.layout.run_id,
            "project_id": ctx.project_id,
            "runtime": stage.runtime,
            "status": status,
            "started": started,
            "ended": _now(),
            "tool_versions": self.env.fingerprint(),
            "params": plan,
            "outputs": outputs,
            "checks": [check.as_dict() for check in checks],
            "cache_key": key,
            "reused": False,
        }
        dump_json(ctx.layout.manifest_path(stage.name), manifest)
        return manifest

    def _fail(self, run_id, states, name, ctx, message, key, started=None):
        manifest = {"stage": name, "run_id": run_id, "status": "failed",
                    "started": started or _now(), "ended": _now(),
                    "tool_versions": self.env.fingerprint(), "params": {},
                    "outputs": [], "checks": [Check("stage_exception", "fail", message).as_dict()],
                    "cache_key": key, "reused": False}
        try:
            dump_json(ctx.layout.manifest_path(name), manifest)
        except OSError:
            pass
        self._set(run_id, states, name, "failed", message)
        self._finish(run_id, "failed", f"阶段 {name} 失败：{message}")

    def _stop(self, run_id, states, name=None, started=None, key=None):
        """End a run because a stop was requested. Never reported as a failure."""
        if name:
            manifest = {"stage": name, "run_id": run_id, "status": "interrupted",
                        "started": started or _now(), "ended": _now(),
                        "tool_versions": self.env.fingerprint(), "params": {},
                        "outputs": [], "checks": [Check("stage_interrupted", "warn",
                                                        "已按请求停止，阶段未完成").as_dict()],
                        "cache_key": key, "reused": False}
            try:
                dump_json(self.paths.run(run_id).manifest_path(name), manifest)
            except OSError:
                pass
            self._set(run_id, states, name, "interrupted", "已按请求停止")
        self._finish(run_id, "interrupted", "已按请求停止，可从中断的阶段继续")

    def _set(self, run_id, states, name, status, message, blocking=False):
        states[name] = {**states.get(name, {}), "status": status, "message": message,
                        "blocking": blocking, "updated": _now()}
        self.store.update_run(run_id, stages=states)

    def _finish(self, run_id, status, message):
        self.store.update_run(run_id, status=status, message=message, ended=_now())


def load_default_stages():
    """Import the stage implementations that exist on this checkout.

    Each group is optional so the module can be developed and tested one runtime
    at a time; the pipeline reports what is missing instead of crashing.

    The groups are imported through the package they belong to, so the result
    is the same object graph no matter how the application was started. A
    hardcoded module path here used to load a second, independent copy of the
    stage classes when the workbench ran under its own package name.
    """
    stages: list[Stage] = []
    errors: dict[str, str] = {}
    for module_name in ("gis.stages", "hms.stages", "report.stages"):
        try:
            module = importlib.import_module(f".{module_name}", __package__)
            stages.extend(module.stages())
        except Exception as exc:  # noqa: BLE001 - a missing group must not break the API
            errors[module_name] = f"{type(exc).__name__}: {exc}"
    return stages, errors
