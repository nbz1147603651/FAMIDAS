"""End-to-end smoke of the hydrology module on a synthetic DEM.

Runs the real pipeline (QGIS/GRASS → HEC-HMS → DSS → LaTeX) in-process through
:class:`HydroService`, acknowledging the two human review gates with an explicit
note. Nothing produced here is a project result: the terrain is synthetic and
the hydrological parameters are test inputs.

Usage, from the repository root::

    python tests/hydro_e2e_smoke.py            # two rainfall durations
    python tests/hydro_e2e_smoke.py --full     # 30/60/180/360 min, as in the manual
    python tests/hydro_e2e_smoke.py --durations 10,15,20,25,30,60,180,360
    python tests/hydro_e2e_smoke.py --keep     # reuse an existing workspace
    python tests/hydro_e2e_smoke.py --stop-after S05_characteristics   # partial check
    python tests/hydro_e2e_smoke.py --resume <run_id>   # continue a run, keep finished stages

``PYTHONPATH`` must contain the repository root when the script is started by
path (``-m tests.hydro_e2e_smoke`` does not resolve here because another
``tests`` package is installed).

The script exits non-zero when a stage fails, when data is missing or when a
stage implementation is not registered, so it can be used as a release check.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from backend.famidas.hydro.api import HydroService
from backend.famidas.hydro.gis.runner import QgisRunner
from backend.famidas.hydro.gis.synthetic import create_synthetic_dem

REVIEW_NOTE = "合成 DEM 冒烟：自动确认（测试数据，不是项目结论）"
PROJECT_ID = "e2e_synthetic"


def build_config(dem, bridges_csv, durations, lag_mode):
    """Project configuration for the smoke run.

    CN, PRF and the rainfall formula are the values written in the manuals; the
    CN source says plainly that this is test input. Lag is derived from the
    synthetic terrain (Kirpich × 0.6) unless a table is requested, so the run
    never invents a calibrated lag time.
    """
    transform = {"method": "SCS_UH", "lag_mode": lag_mode, "prf": 484}
    if lag_mode == "table":
        transform["lag_table"] = {"B1": 30, "B2": 30}
        transform["tc_method"] = None
        transform["lag_factor"] = 0.6
    else:
        transform["lag_table"] = None
        transform["tc_method"] = "kirpich"
        transform["lag_factor"] = 0.6
    return {
        "project_id": PROJECT_ID,
        "name": "合成 DEM 端到端冒烟",
        "crs": "EPSG:32633",
        "dem_inputs": [str(dem)],
        "bridges_file": str(bridges_csv),
        "hydro": {
            "rainfall": {"mode": "formula",
                         "formula": {"a": 5.818, "b_T": 0.177, "b_D": 0.455, "factor": 1.15},
                         "return_periods": [100], "durations_min": list(durations),
                         "dt_min": 5, "pattern": "uniform",
                         "rain_policy": "formula_full_precision"},
            "loss": {"method": "SCS_CN", "cn_mode": "uniform", "cn": 74,
                     "cn_source": "冒烟测试输入：沿用手册历史基线 CN=74（非真实数据）",
                     "ia": "auto_0.2S", "impervious_pct": 0},
            "transform": transform,
            "baseflow": {"method": "none"},
            "control": {"start": "2000-01-01T00:00:00", "duration_h": 36, "dt_min": 1},
        },
        "options": {"stream_threshold_km2": 0.02, "working_resolution_m": None,
                    "outlet_snap_max_m": 50, "temp_dir": None},
    }


def print_state(state):
    print(f"运行 {state['run_id']}：{state['status']}"
          + (f"（{state['message']}）" if state.get("message") else ""))
    for stage in state["stages"]:
        checks = stage.get("checks") or []
        marks = " ".join(f"{c['id']}={c['status']}" for c in checks) or "无检查项"
        print(f"  {stage['stage']:<22} {stage['status']:<12} {stage.get('message') or ''}")
        print(f"      {marks}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]
                                              / "hydro_workspace" / "_smoke" / "e2e"))
    parser.add_argument("--full", action="store_true", help="use 30/60/180/360 min durations")
    parser.add_argument("--durations", default=None, metavar="MIN,MIN,...",
                        help="comma separated rainfall durations in minutes; overrides --full. "
                             "Use it to bracket the critical duration: the envelope check "
                             "flags a maximum that sits on the edge of the tested set.")
    parser.add_argument("--lag-mode", choices=("tc_formula", "table"), default="tc_formula")
    parser.add_argument("--stop-after", default=None,
                        help="run only up to this stage (for a partial check, e.g. S05_characteristics)")
    parser.add_argument("--keep", action="store_true", help="reuse an existing workspace")
    parser.add_argument("--resume", default=None, metavar="RUN_ID",
                        help="continue an existing run instead of building a new one; "
                             "the workspace is always kept")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if args.resume:
        args.keep = True
    if root.exists() and not args.keep:
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    durations = (30, 60, 180, 360) if args.full else (30, 180)
    if args.durations:
        try:
            durations = tuple(int(part) for part in args.durations.split(",") if part.strip())
        except ValueError:
            print(f"--durations 只能包含整数分钟：{args.durations}")
            return 2
        if not durations or any(value <= 0 for value in durations):
            print(f"--durations 必须给出正的分钟数：{args.durations}")
            return 2

    service = HydroService(root / "hydro")
    env = service.env
    print("工具链：" + "；".join(f"{tool.name}={tool.version or '—'}" for tool in
                                [env.qgis_process, env.grass, env.gdalinfo, env.hms_cmd,
                                 env.latexmk, env.xelatex]))
    if env.problems:
        print("环境问题：" + "；".join(env.problems))

    started = time.time()
    pipeline = service.pipeline
    from backend.famidas.hydro.layout import STAGES
    if args.stop_after and args.stop_after not in STAGES:
        print(f"未知阶段：{args.stop_after}")
        return 2
    if args.resume and args.stop_after:
        print("--resume 会从第一个未完成阶段一直执行到末尾，不能与 --stop-after 同用")
        return 2
    wanted = STAGES[:STAGES.index(args.stop_after) + 1] if args.stop_after else list(STAGES)
    missing = [name for name in wanted if name not in pipeline.stages]
    if missing:
        print("以下阶段尚未实现，无法完成验证：" + "、".join(missing))
        return 2

    if args.resume:
        run_id = args.resume
        print(f"续跑 {run_id}：已满足的阶段复用，只执行未完成阶段")
        pipeline.resume(run_id, background=False)
    else:
        runner = QgisRunner(env=env, workdir=root / "gis_work")
        synthetic = create_synthetic_dem(root / "input", runner)
        print(f"合成 DEM：{synthetic['dem']}（{time.time() - started:.1f} s）")
        config = build_config(synthetic["dem"], synthetic["bridges"], durations, args.lag_mode)
        service.create_project({"config": config})
        run_id = pipeline.start(PROJECT_ID, stop_after=args.stop_after, background=False)["run_id"]
    for _ in range(12):
        state = pipeline.status(run_id)
        if state["status"] != "needs_review":
            break
        blocking = [row for row in state["stages"]
                    if row.get("status") == "needs_review" and row.get("blocking")]
        if not blocking:
            break
        for row in blocking:
            print(f"人工闸门 {row['stage']}：{row.get('message') or ''} → 写入核定说明")
            pipeline.acknowledge(run_id, row["stage"], note=REVIEW_NOTE)
        pipeline.resume(run_id, background=False)

    state = pipeline.status(run_id)
    print_state(state)
    summary = {"run_id": run_id, "status": state["status"], "message": state.get("message"),
               "seconds": round(time.time() - started, 1),
               "stages": {row["stage"]: row["status"] for row in state["stages"]},
               "missing": state["missing"]}
    report = service.paths.run(run_id).stage_file("S14_report", "report.pdf")
    if report.is_file():
        summary["report_pdf"] = str(report)
        summary["report_bytes"] = report.stat().st_size
        print(f"报告 PDF：{report}（{report.stat().st_size} 字节）")
    release = service.paths.run(run_id).stage_file("S15_release", "release_manifest.json")
    if release.is_file():
        summary["release_manifest"] = json.loads(release.read_text(encoding="utf-8"))
        print(f"发布清单：{release}")
    (root / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str),
                                       encoding="utf-8")
    print(f"总耗时 {summary['seconds']} s，汇总写入 {root / 'summary.json'}")
    if args.stop_after:
        done = all(summary["stages"].get(name) in ("complete", "reused", "needs_review")
                   for name in wanted)
        return 0 if done and state["status"] in ("complete", "needs_review") else 1
    # A run that ends with non-blocking review items is a legitimate outcome: the
    # manual requires those items to be surfaced, not suppressed.
    return 0 if state["status"] in ("complete", "needs_review") and report.is_file() else 1


if __name__ == "__main__":
    sys.exit(main())
