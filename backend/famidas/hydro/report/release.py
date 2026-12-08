"""S15 — the release manifest and the QA summary.

The manifest lists every product of the run with its path and its digest, so a
reviewer can tell which file was delivered and prove that it is the file the
pipeline produced. It also states whether HEC-HMS really ran: the evidence is
the console log of the HMS stage and the DSS catalogue, never an assumption.

``qa_summary.json`` collects the checks of S11–S14 of *this* run and records
the digest of the delivered PDF. The digest is computed from the file that is
handed over, so the QA record and the delivery cannot drift apart.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from ..contracts import Check, ContractError, load_json, sha256_file
from ..stage import Stage, StageContext
from . import resolve_upstream, sha256_path

STAGE_VERSION = "1.0"

#: Sections of the release manifest.
SECTIONS = ("inputs", "recipe", "components", "logs", "dss", "csv", "tables",
            "figures", "tex", "pdf")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _record(path, base=None, stage="", kind=""):
    target = path
    record = {"path": str(target if base is None else target.relative_to(base)).replace("\\", "/"),
              "stage": stage, "kind": kind}
    record.update(sha256_file(target))
    return record


def _recipe_record(ctx):
    """The recipe of the run: the project configuration that produced it."""
    text = json.dumps(ctx.config, ensure_ascii=False, sort_keys=True, default=str)
    import hashlib
    return {"path": "project.json", "stage": "S00_inventory", "kind": "recipe",
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "bytes": len(text.encode("utf-8")),
            "hash_kind": "full",
            "source": "项目配置（字典的规范序列化）",
            "project_id": ctx.project_id}


def _hms_evidence(ctx):
    """Whether HEC-HMS really ran, and the files that prove it.

    Only the products of the HMS stage prove it: the console log of the
    computation and the output DSS. The catalogue of S10 shows that a DSS was
    read, not that HMS computed anything, so it is recorded separately.
    """
    evidence = []
    stage_dir = ctx.layout.stage_dir("S09_hms_run")
    if stage_dir.is_dir():
        for path in sorted(stage_dir.rglob("*")):
            if path.is_file() and path.suffix.lower() in (".log", ".txt", ".dss"):
                evidence.append(str(path.relative_to(ctx.layout.run_dir)).replace("\\", "/"))
    return bool(evidence), evidence


def collect_manifest(ctx):
    """The release manifest of this run."""
    run_dir = ctx.layout.run_dir
    sections: dict[str, list] = {name: [] for name in SECTIONS}

    for stage, name in (("S05_characteristics", "gis_parameters.csv"),
                        ("S06_parameters", "parameters.csv"),
                        ("S07_rainfall", "scenarios.csv"),
                        ("S10_dss_extract", "series.csv"),
                        ("S10_dss_extract", "dss_catalog.csv")):
        path = resolve_upstream(ctx, name, required=False)
        if path is None:
            continue
        sections["inputs"].append(_record(path, run_dir, stage, "input"))
    catalogue = resolve_upstream(ctx, "dss_catalog.csv", required=False)
    if catalogue is not None:
        sections["dss"].append(_record(catalogue, run_dir, "S10_dss_extract", "dss"))

    for stage, name in (("S05_characteristics", "basins.geojson"),
                        ("S05_characteristics", "longest_path.geojson"),
                        ("S03_outlets", "outlets.csv")):
        path = resolve_upstream(ctx, name, required=False)
        if path is None:
            continue
        sections["components"].append(_record(path, run_dir, stage, "component"))

    sections["recipe"].append(_recipe_record(ctx))

    for stage in ("S11_validate", "S12_summarise", "S13_figures", "S14_report"):
        directory = ctx.layout.stage_dir(stage)
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            relative = str(path.relative_to(run_dir)).replace("\\", "/")
            if path.suffix.lower() == ".csv":
                sections["csv"].append(_record(path, run_dir, stage, "csv"))
            elif path.suffix.lower() == ".log":
                sections["logs"].append(_record(path, run_dir, stage, "log"))
            elif relative.startswith("S12_summarise/tables/"):
                sections["tables"].append(_record(path, run_dir, stage, "table"))
            elif relative.startswith("S13_figures/figures/"):
                sections["figures"].append(_record(path, run_dir, stage, "figure"))
            elif path.suffix.lower() == ".tex":
                sections["tex"].append(_record(path, run_dir, stage, "tex"))
            elif path.suffix.lower() == ".pdf" and stage == "S14_report":
                sections["pdf"].append(_record(path, run_dir, stage, "pdf"))

    hms_executed, evidence = _hms_evidence(ctx)
    catalogue = resolve_upstream(ctx, "dss_catalog.csv", required=False)
    totals = {"files": 0, "bytes": 0}
    for name in SECTIONS:
        for record in sections[name]:
            totals["files"] += 1
            totals["bytes"] += int(record.get("bytes") or 0)
    return {
        "stage": "S15_release",
        "run_id": ctx.layout.run_id,
        "project_id": ctx.project_id,
        "generated": _now(),
        "hms_executed": hms_executed,
        "hms_evidence": evidence,
        "dss_catalog": (str(catalogue.relative_to(ctx.layout.run_dir)).replace("\\", "/")
                        if catalogue is not None else ""),
        "sections": sections,
        "totals": totals,
    }


def collect_qa(ctx):
    """The QA summary of this run."""
    items = []
    qa = load_json(ctx.upstream("S11_validate", "qa_results.json"))
    for layer, entries in (qa.get("layers") or {}).items():
        for entry in entries:
            items.append({"stage": "S11_validate", "layer": layer,
                          "id": entry.get("id"), "status": entry.get("status"),
                          "detail": entry.get("detail", "")})
    for stage, name in (("S12_summarise", "checks.json"),
                        ("S13_figures", "checks.json"),
                        ("S14_report", "checks.json")):
        path = ctx.upstream(stage, name)
        if not path.is_file():
            continue
        for entry in (load_json(path).get("checks") or []):
            items.append({"stage": stage, "layer": stage,
                          "id": entry.get("id"), "status": entry.get("status"),
                          "detail": entry.get("detail", "")})

    counts = {"pass": 0, "warn": 0, "fail": 0, "needs_review": 0}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    order = {"pass": 0, "warn": 1, "needs_review": 2, "fail": 3}
    worst = "pass"
    for item in items:
        if order.get(item["status"], 0) > order[worst]:
            worst = item["status"]

    pdf = ctx.upstream("S14_report", "report.pdf")
    pdf_record = None
    if pdf.is_file():
        pdf_record = _record(pdf, ctx.layout.run_dir, "S14_report", "pdf")
    log = ctx.upstream("S14_report", "build/report.log")
    build = load_json(ctx.upstream("S14_report", "build_report.json")) \
        if ctx.upstream("S14_report", "build_report.json").is_file() else {}
    return {
        "stage": "S15_release",
        "generated": _now(),
        "counts": counts,
        "worst": worst,
        "items": items,
        "pdf": pdf_record,
        "pdf_pages": build.get("pdf_pages"),
        "log": str(log.relative_to(ctx.layout.run_dir)).replace("\\", "/") if log.is_file() else "",
        "log_sha256": sha256_path(log) if log.is_file() else "",
    }


class ReleaseStage(Stage):
    """S15: the release manifest and the QA summary."""

    name = "S15_release"
    runtime = "backend"
    depends_on = ("S11_validate", "S12_summarise", "S13_figures", "S14_report")
    stop_on_review = False
    outputs = ("release_manifest.json", "qa_summary.json")

    def input_files(self, ctx: StageContext):
        paths = []
        for stage, name in (("S11_validate", "qa_results.json"),
                            ("S12_summarise", "report_payload.json"),
                            ("S13_figures", "figures_manifest.json"),
                            ("S14_report", "report.pdf"),
                            ("S14_report", "build/report.log")):
            path = ctx.upstream(stage, name)
            if path.is_file():
                paths.append(path)
        return paths

    def plan(self, ctx: StageContext):
        return {"stage_version": STAGE_VERSION, "sections": list(SECTIONS),
                "hash": "sha256", "hms_evidence": ["S09_hms_run 日志", "dss_catalog.csv"]}

    def run(self, ctx: StageContext):
        pdf = ctx.upstream("S14_report", "report.pdf")
        if not pdf.is_file():
            raise ContractError("缺少交付文件：S14_report/report.pdf")
        log = ctx.upstream("S14_report", "build/report.log")
        if not log.is_file():
            raise ContractError("缺少编译日志：S14_report/build/report.log")
        manifest = collect_manifest(ctx)
        summary = collect_qa(ctx)
        ctx.write_json("release_manifest.json", manifest)
        ctx.write_json("qa_summary.json", summary)

    def verify(self, ctx: StageContext):
        checks = []
        manifest_path = ctx.path("release_manifest.json")
        summary_path = ctx.path("qa_summary.json")
        if not manifest_path.is_file() or not summary_path.is_file():
            return [Check("release_products_present", "fail",
                          "缺少 release_manifest.json 或 qa_summary.json")]
        manifest = load_json(manifest_path)
        summary = load_json(summary_path)
        missing = []
        for section, records in (manifest.get("sections") or {}).items():
            for record in records:
                if "path" not in record:
                    missing.append(f"{section}:{record}")
        checks.append(Check("release_manifest_complete", "fail" if missing else "pass",
                            f"清单条目不完整：{missing[:4]}" if missing
                            else f"清单覆盖 {manifest.get('totals', {}).get('files')} 个文件"))
        pdf = ctx.upstream("S14_report", "report.pdf")
        digest = sha256_file(pdf)["sha256"]
        recorded = (summary.get("pdf") or {}).get("sha256")
        checks.append(Check("qa_pdf_hash_matches_delivery",
                            "pass" if recorded == digest else "fail",
                            f"QA 记录的 PDF 哈希与交付文件一致（{digest[:12]}…）"
                            if recorded == digest
                            else f"QA 记录的 PDF 哈希 {recorded} 与交付文件 {digest} 不一致"))
        fails = [item for item in summary.get("items", []) if item.get("status") == "fail"]
        checks.append(Check("release_gate", "fail" if fails else "pass",
                            "存在未通过的检查项：" + "；".join(item.get("id", "") for item in fails[:6])
                            if fails else "发布门槛：没有未通过的检查项"))
        checks.append(Check("hms_execution_recorded", "pass",
                            f"HMS 是否实际运行：{'是' if manifest.get('hms_executed') else '否'}"
                            f"（证据：{'、'.join(manifest.get('hms_evidence') or []) or '无 S09 计算日志或输出 DSS'}）"))
        return checks
