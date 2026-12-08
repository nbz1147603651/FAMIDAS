"""S12 — statistics, duration envelopes, area audit and the report payload.

``report_payload.json`` is the single source of every number that the report
shows. The template of S14 only renders what is written here, so a value can
never appear with two different values in the summary, the body, a table and a
figure caption.

Three products need care:

* the **duration envelope** compares only cases of the same parameter
  version, the same return period, the same rain pattern / rain policy and the
  same computation step. It is an envelope of the *tested* durations, not a
  determined critical duration: when the maximum sits on the edge of the scan
  the envelope is flagged ``needs_review``.
* the **area audit** has three columns: the GIS geometry area, the area that
  actually entered HMS and a diagnostic area back-calculated from ``V/(1000·Pe)``.
  The diagnostic column is an observation, never an independent verification,
  and it is marked as such.
* the **display precision** is a formatting rule of the report. The internal
  numbers keep their full precision; the number of digits shown says nothing
  about the accuracy of the underlying data.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from ..contracts import (Check, ContractError, load_json, read_csv_rows,
                          sha256_file, write_csv_rows)
from ..stage import Stage, StageContext
from . import fmt, macro_name, resolve_upstream

STAGE_VERSION = "1.0"

#: Columns of the envelope table.
ENVELOPE_FIELDS = ("bridge_id", "hms_name", "T_year", "parameter_set_id",
                    "rain_pattern", "rain_policy", "compute_dt_min",
                    "n_tested_durations", "tested_durations_min",
                    "Qpeak_envelope_m3s", "controlling_D_min",
                    "controlling_Qpeak_m3s", "controlling_evidence_status",
                    "at_scan_boundary", "envelope_evidence_status",
                    "n_cases", "note")

#: Columns of the area audit table.
AREA_FIELDS = ("bridge_id", "hms_name", "scenario_id", "T_year", "D_min",
               "area_geometry_km2", "area_geometry_source", "area_hms_input_km2",
               "area_hms_input_source", "area_diagnostic_km2",
               "area_diagnostic_evidence", "deviation_hms_vs_geometry_pct",
               "deviation_diagnostic_vs_hms_pct", "note")

#: The formatting rule of the report. Digits are a typographic convention.
DISPLAY_PRECISION = {
    "Qpeak_m3s": {"digits": 2, "unit": "m3/s"},
    "t_peak_min": {"digits": 0, "unit": "min"},
    "V_m3": {"digits": 0, "unit": "m3"},
    "rain_mm": {"digits": 2, "unit": "mm"},
    "excess_mm": {"digits": 3, "unit": "mm"},
    "loss_mm": {"digits": 3, "unit": "mm"},
    "area_km2": {"digits": 4, "unit": "km2"},
    "deviation_pct": {"digits": 2, "unit": "%"},
    "longest_path_m": {"digits": 1, "unit": "m"},
    "depth_mm": {"digits": 3, "unit": "mm"},
    "count": {"digits": 0, "unit": ""},
}

DISPLAY_NOTE = ("表中的位数是报告的排版约定，不表示测量精度；内部数值以全精度保存，"
                "只在排版时取整。")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _num(value):
    try:
        if value is None or value == "":
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _text(value, digits=2):
    return fmt(value, digits)


# ------------------------------------------------------------------- envelopes


def build_envelopes(cases, scenarios, parameter_set_id, parameters=()):
    """Duration envelopes per bridge and return period.

    Only cases of the same parameter version, return period, rain pattern,
    rain policy and computation step are compared with each other.
    """
    by_scenario = {str(row.get("scenario_id") or ""): row for row in scenarios}
    names = {str(row.get("bridge_id") or ""): str(row.get("hms_name") or "")
             for row in parameters}
    groups: dict[tuple, list] = {}
    for case in cases:
        if case.get("Qpeak_m3s") in (None, ""):
            continue
        scenario = by_scenario.get(case.get("scenario_id"), {})
        key = (case.get("bridge_id"), _num(scenario.get("T_year")),
               case.get("parameter_set_id") or parameter_set_id,
               scenario.get("rain_pattern"), scenario.get("rain_policy"),
               _num(scenario.get("dt_compute_min")))
        groups.setdefault(key, []).append(case)

    envelopes = []
    for key, members in sorted(groups.items(), key=lambda item: str(item[0])):
        bridge_id, period, version, pattern, policy, step = key
        ordered = sorted(members, key=lambda case: (_num(case.get("D_min")) or 0.0))
        peaks = [(_num(case.get("D_min")), _num(case.get("Qpeak_m3s")), case) for case in ordered]
        envelope_peak = max(peak for _, peak, _case in peaks)
        controlling = next((item for item in peaks if item[1] == envelope_peak), None)
        durations = sorted({duration for duration, _peak, _case in peaks})
        boundary = controlling is not None and controlling[0] in (durations[0], durations[-1])
        statuses = {case.get("evidence_status") for case in ordered}
        envelope_status = "complete" if statuses <= {"complete"} else "peak_only"
        notes = []
        if boundary:
            notes.append(f"峰值落在扫描边界（D={controlling[0]:g} min 为已测试历时的边界），"
                         "不能据此确定临界历时，需要扩展历时扫描")
        if "peak_only" in statuses:
            notes.append("包络中包含 peak_only 案例（缺测或未给出洪量），其峰值仅代表观测到的最大值")
        envelopes.append({
            "bridge_id": bridge_id,
            "hms_name": names.get(bridge_id) or ordered[0].get("hms_name", ""),
            "T_year": period,
            "parameter_set_id": version,
            "rain_pattern": pattern,
            "rain_policy": policy,
            "compute_dt_min": step,
            "n_tested_durations": len(durations),
            "tested_durations_min": ";".join(f"{value:g}" for value in durations),
            "Qpeak_envelope_m3s": envelope_peak,
            "controlling_D_min": controlling[0] if controlling else None,
            "controlling_Qpeak_m3s": controlling[1] if controlling else None,
            "controlling_evidence_status": controlling[2].get("evidence_status") if controlling else "",
            "at_scan_boundary": "yes" if boundary else "no",
            "envelope_evidence_status": envelope_status,
            "n_cases": len(ordered),
            "note": "；".join(notes),
            "points": [{"D_min": duration, "Qpeak_m3s": peak,
                        "evidence_status": case.get("evidence_status")}
                       for duration, peak, case in peaks],
        })
    return envelopes


# ------------------------------------------------------------------ area audit


def build_area_audit(cases, parameters, gis_rows):
    """Three area columns per case: GIS geometry, HMS input, diagnostic."""
    parameter_by_bridge = {str(row.get("bridge_id") or ""): row for row in parameters}
    gis_by_bridge = {str(row.get("bridge_id") or ""): row for row in gis_rows}
    rows = []
    for case in cases:
        bridge_id = str(case.get("bridge_id") or "")
        parameter = parameter_by_bridge.get(bridge_id, {})
        gis = gis_by_bridge.get(bridge_id, {})
        geometry = _num(gis.get("area_geometry_km2"))
        geometry_source = "S05 gis_parameters.csv（GIS 几何面积）" if geometry is not None else ""
        if geometry is None:
            geometry = _num(parameter.get("area_geometry_km2"))
            geometry_source = "S06 parameters.csv（GIS 几何面积）" if geometry is not None else ""
        adopted = _num(parameter.get("area_hms_input_km2"))
        adopted_source = "S06 parameters.csv（送入 HMS 的面积）" if adopted is not None else ""
        diagnostic = None
        deviation_diagnostic = None
        if (case.get("V_m3") not in (None, "") and case.get("excess_mm") not in (None, "")
                and _num(case.get("excess_mm"))):
            diagnostic = _num(case.get("V_m3")) / (1000.0 * _num(case.get("excess_mm")))
            if adopted:
                deviation_diagnostic = 100.0 * (diagnostic - adopted) / adopted
        deviation_hms = None
        if geometry and adopted:
            deviation_hms = 100.0 * (adopted - geometry) / geometry
        note = ("诊断面积由 V/(1000·Pe) 反推，仅作诊断列，不参与任何独立验证"
                if diagnostic is not None else
                "该案例没有洪量与净雨，诊断面积不可计算")
        rows.append({
            "bridge_id": bridge_id,
            "hms_name": parameter.get("hms_name", ""),
            "scenario_id": case.get("scenario_id", ""),
            "T_year": case.get("T_year", ""),
            "D_min": case.get("D_min", ""),
            "area_geometry_km2": geometry,
            "area_geometry_source": geometry_source,
            "area_hms_input_km2": adopted,
            "area_hms_input_source": adopted_source,
            "area_diagnostic_km2": diagnostic,
            "area_diagnostic_evidence": "diagnostic_only" if diagnostic is not None else "",
            "deviation_hms_vs_geometry_pct": deviation_hms,
            "deviation_diagnostic_vs_hms_pct": deviation_diagnostic,
            "note": note,
        })
    return rows


# ------------------------------------------------------------------- the payload


def build_payload(*, meta, cases, envelopes, area_audit, scenarios, parameters,
                  qa, input_files, figures, notes, manual_gates):
    """Assemble the payload: the only source of numbers in the report."""
    statistics = []
    for case in cases:
        record = dict(case)
        record["Qpeak_text"] = _text(case.get("Qpeak_m3s"), DISPLAY_PRECISION["Qpeak_m3s"]["digits"])
        record["t_peak_text"] = _text(case.get("t_peak_min"), DISPLAY_PRECISION["t_peak_min"]["digits"])
        record["V_text"] = _text(case.get("V_m3"), DISPLAY_PRECISION["V_m3"]["digits"])
        record["rain_text"] = _text(case.get("rain_mm"), DISPLAY_PRECISION["rain_mm"]["digits"])
        record["excess_text"] = _text(case.get("excess_mm"), DISPLAY_PRECISION["excess_mm"]["digits"])
        record["loss_text"] = _text(case.get("loss_mm"), DISPLAY_PRECISION["loss_mm"]["digits"])
        record["area_text"] = _text(case.get("area_hms_input_km2"),
                                    DISPLAY_PRECISION["area_km2"]["digits"])
        record["deviation_text"] = _text(case.get("deviation_pct"),
                                         DISPLAY_PRECISION["deviation_pct"]["digits"])
        record["expected_volume_text"] = _text(case.get("expected_volume_m3"),
                                               DISPLAY_PRECISION["V_m3"]["digits"])
        record["T_text"] = _text(case.get("T_year"), 0)
        record["D_text"] = _text(case.get("D_min"), 0)
        statistics.append(record)

    envelope_records = []
    for envelope in envelopes:
        record = dict(envelope)
        record["Qpeak_envelope_text"] = _text(envelope.get("Qpeak_envelope_m3s"),
                                              DISPLAY_PRECISION["Qpeak_m3s"]["digits"])
        record["controlling_D_text"] = _text(envelope.get("controlling_D_min"), 0)
        record["T_text"] = _text(envelope.get("T_year"), 0)
        envelope_records.append(record)

    area_records = []
    for row in area_audit:
        record = dict(row)
        record["area_geometry_text"] = _text(row.get("area_geometry_km2"),
                                              DISPLAY_PRECISION["area_km2"]["digits"])
        record["area_hms_input_text"] = _text(row.get("area_hms_input_km2"),
                                              DISPLAY_PRECISION["area_km2"]["digits"])
        record["area_diagnostic_text"] = _text(row.get("area_diagnostic_km2"),
                                               DISPLAY_PRECISION["area_km2"]["digits"])
        record["deviation_hms_text"] = _text(row.get("deviation_hms_vs_geometry_pct"),
                                             DISPLAY_PRECISION["deviation_pct"]["digits"])
        record["deviation_diagnostic_text"] = _text(row.get("deviation_diagnostic_vs_hms_pct"),
                                                     DISPLAY_PRECISION["deviation_pct"]["digits"])
        area_records.append(record)

    scenario_records = []
    for row in scenarios:
        record = dict(row)
        record["rain_total_text"] = _text(row.get("rain_total_mm"),
                                          DISPLAY_PRECISION["rain_mm"]["digits"])
        scenario_records.append(record)

    bridge_records = []
    for row in parameters:
        record = dict(row)
        record["area_geometry_text"] = _text(row.get("area_geometry_km2"),
                                              DISPLAY_PRECISION["area_km2"]["digits"])
        record["area_hms_input_text"] = _text(row.get("area_hms_input_km2"),
                                              DISPLAY_PRECISION["area_km2"]["digits"])
        bridge_records.append(record)

    counts = {
        "scenarios": len(scenario_records),
        "bridges": len(bridge_records),
        "cases": len(statistics),
        "cases_complete": sum(1 for row in statistics if row.get("evidence_status") == "complete"),
        "cases_peak_only": sum(1 for row in statistics if row.get("evidence_status") == "peak_only"),
        "cases_failed": sum(1 for row in statistics if row.get("evidence_status") == "failed"),
        "cases_not_run": sum(1 for row in statistics if row.get("evidence_status") == "not_run"),
        "figures": len(figures),
        "review_items": sum(1 for item in (qa.get("layers") or {}).values()
                             for entry in item if entry.get("status") == "needs_review"),
    }

    return {
        "meta": meta,
        "counts": counts,
        "display_precision": {**DISPLAY_PRECISION, "note": DISPLAY_NOTE},
        "scenarios": scenario_records,
        "bridges": bridge_records,
        "statistics": statistics,
        "envelopes": envelope_records,
        "area_audit": area_records,
        "qa": qa,
        "figures": figures,
        "input_files": input_files,
        "notes": notes,
        "manual_gates": manual_gates,
    }


# ------------------------------------------------------------------ LaTeX macros


def build_auto_values(payload) -> str:
    """LaTeX macros for the headline numbers.

    Macro names consist of letters only: no digits and no underscores, so the
    names stay valid in every LaTeX context.
    """
    counts = payload.get("counts") or {}
    qa = payload.get("qa") or {}
    lines = ["% 由 S12_summarise 自动生成；数值来自 report_payload.json，请勿手工编辑。"]
    used = set()

    def add(name, value):
        if name in used:
            return
        used.add(name)
        lines.append(f"\\newcommand{{\\{name}}}{{{value}}}")

    add("ScenarioCount", counts.get("scenarios", 0))
    add("BridgeCount", counts.get("bridges", 0))
    add("CaseCount", counts.get("cases", 0))
    add("CompleteCaseCount", counts.get("cases_complete", 0))
    add("PeakOnlyCaseCount", counts.get("cases_peak_only", 0))
    add("NotRunCaseCount", counts.get("cases_not_run", 0))
    add("FigureCount", counts.get("figures", 0))
    add("ReviewItemCount", counts.get("review_items", 0))
    add("QaWorstStatus", (qa.get("worst") or "pass").replace("_", ""))
    for envelope in payload.get("envelopes") or []:
        bridge = macro_name(envelope.get("bridge_id"))
        add(f"EnvelopePeak{bridge}",
            _text(envelope.get("Qpeak_envelope_m3s"), DISPLAY_PRECISION["Qpeak_m3s"]["digits"]))
        add(f"EnvelopeDuration{bridge}", _text(envelope.get("controlling_D_min"), 0))
    for case in payload.get("statistics") or []:
        if case.get("evidence_status") != "complete":
            continue
        bridge = macro_name(case.get("bridge_id"))
        scenario = macro_name(case.get("scenario_id"))
        add(f"Qpeak{bridge}{scenario}",
            _text(case.get("Qpeak_m3s"), DISPLAY_PRECISION["Qpeak_m3s"]["digits"]))
        add(f"PeakTime{bridge}{scenario}", _text(case.get("t_peak_min"), 0))
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------ tables


def _table(table_id, title, source, columns, rows):
    return {"id": table_id, "title_zh": title, "source": source,
            "columns": columns, "rows": rows}


def build_tables(payload, scenarios, parameters, area_audit):
    """The table data, exported one file per table."""
    tables = {
        "scenario_statistics": _table(
            "scenario_statistics", "工况逐桥统计",
            "S11_validate/scenario_statistics.csv",
            [{"key": "scenario_id", "title_zh": "工况", "unit": ""},
             {"key": "bridge_id", "title_zh": "桥位", "unit": ""},
             {"key": "T_year", "title_zh": "T", "unit": "a"},
             {"key": "D_min", "title_zh": "D", "unit": "min"},
             {"key": "Qpeak_text", "title_zh": "洪峰流量", "unit": "m³/s"},
             {"key": "t_peak_text", "title_zh": "峰时", "unit": "min"},
             {"key": "V_text", "title_zh": "洪量", "unit": "m³"},
             {"key": "rain_text", "title_zh": "降雨", "unit": "mm"},
             {"key": "excess_text", "title_zh": "净雨", "unit": "mm"},
             {"key": "area_text", "title_zh": "HMS 面积", "unit": "km²"},
             {"key": "evidence_status", "title_zh": "证据状态", "unit": ""},
             {"key": "deviation_text", "title_zh": "V 偏差", "unit": "%"}],
            payload["statistics"]),
        "bridge_envelopes": _table(
            "bridge_envelopes", "已测试历时包络",
            "S12_summarise/bridge_envelopes.csv",
            [{"key": "bridge_id", "title_zh": "桥位", "unit": ""},
             {"key": "T_year", "title_zh": "T", "unit": "a"},
             {"key": "tested_durations_min", "title_zh": "已测试历时", "unit": "min"},
             {"key": "Qpeak_envelope_text", "title_zh": "包络洪峰", "unit": "m³/s"},
             {"key": "controlling_D_text", "title_zh": "控制历时（候选）", "unit": "min"},
             {"key": "at_scan_boundary", "title_zh": "位于扫描边界", "unit": ""},
             {"key": "envelope_evidence_status", "title_zh": "证据状态", "unit": ""},
             {"key": "note", "title_zh": "说明", "unit": ""}],
            payload["envelopes"]),
        "area_audit": _table(
            "area_audit", "面积三列审计",
            "S12_summarise/area_audit.csv",
            [{"key": "bridge_id", "title_zh": "桥位", "unit": ""},
             {"key": "scenario_id", "title_zh": "工况", "unit": ""},
             {"key": "area_geometry_text", "title_zh": "GIS 几何面积", "unit": "km²"},
             {"key": "area_hms_input_text", "title_zh": "HMS 输入面积", "unit": "km²"},
             {"key": "area_diagnostic_text", "title_zh": "诊断面积", "unit": "km²"},
             {"key": "deviation_hms_text", "title_zh": "HMS−GIS", "unit": "%"},
             {"key": "deviation_diagnostic_text", "title_zh": "诊断−HMS", "unit": "%"},
             {"key": "note", "title_zh": "说明", "unit": ""}],
            payload["area_audit"]),
        "rainfall": _table(
            "rainfall", "工况与降雨",
            "S07_rainfall/scenarios.csv 与 rain_<scenario>.csv",
            [{"key": "scenario_id", "title_zh": "工况", "unit": ""},
             {"key": "T_year", "title_zh": "T", "unit": "a"},
             {"key": "D_min", "title_zh": "D", "unit": "min"},
             {"key": "rain_total_text", "title_zh": "总雨量", "unit": "mm"},
             {"key": "dt_rain_min", "title_zh": "雨量步长", "unit": "min"},
             {"key": "dt_compute_min", "title_zh": "计算步长", "unit": "min"},
             {"key": "control_name", "title_zh": "控制名", "unit": ""},
             {"key": "evidence_status", "title_zh": "证据状态", "unit": ""}],
            payload["scenarios"]),
        "loss_excess": _table(
            "loss_excess", "损失与净雨",
            "S11_validate/qa_results.json 的 balance 序列（SCS 曲线数法）",
            [{"key": "scenario_id", "title_zh": "工况", "unit": ""},
             {"key": "bridge_id", "title_zh": "桥位", "unit": ""},
             {"key": "rain_mm", "title_zh": "降雨 P", "unit": "mm"},
             {"key": "loss_mm", "title_zh": "损失", "unit": "mm"},
             {"key": "excess_mm", "title_zh": "净雨 Pe", "unit": "mm"},
             {"key": "cn", "title_zh": "CN", "unit": ""},
             {"key": "ia_mm", "title_zh": "初损 Ia", "unit": "mm"},
             {"key": "storage_mm", "title_zh": "蓄量 S", "unit": "mm"}],
            [{"scenario_id": case.get("scenario_id"), "bridge_id": case.get("bridge_id"),
              "rain_mm": _text(case.get("rain_mm"), 3),
              "loss_mm": _text(case.get("loss_mm"), 3),
              "excess_mm": _text(case.get("excess_mm"), 3),
              "cn": _text(case.get("cn"), 0),
              "ia_mm": _text(case.get("ia_mm"), 3),
              "storage_mm": _text(case.get("storage_mm"), 3)}
             for case in payload["statistics"]]),
        "input_sources": _table(
            "input_sources", "输入数据与哈希",
            "S05/S06/S07/S10 的阶段产物",
            [{"key": "stage", "title_zh": "阶段", "unit": ""},
             {"key": "name", "title_zh": "文件", "unit": ""},
             {"key": "bytes", "title_zh": "字节", "unit": ""},
             {"key": "sha256", "title_zh": "sha256", "unit": ""}],
            payload["input_files"]),
    }
    return tables


# ------------------------------------------------------------------- the stage


class SummariseStage(Stage):
    """S12: statistics, envelopes, area audit and the report payload."""

    name = "S12_summarise"
    runtime = "backend"
    depends_on = ("S11_validate",)
    stop_on_review = False
    outputs = ("bridge_envelopes.csv", "area_audit.csv", "report_payload.json",
               "auto_values.tex", "tables")

    def input_files(self, ctx: StageContext):
        paths = []
        for name in ("qa_results.json", "scenario_statistics.csv"):
            path = ctx.upstream("S11_validate", name)
            if path.is_file():
                paths.append(path)
        for name in ("parameters.csv", "gis_parameters.csv", "scenarios.csv"):
            path = resolve_upstream(ctx, name, required=False)
            if path is not None:
                paths.append(path)
        return paths

    def plan(self, ctx: StageContext):
        return {"stage_version": STAGE_VERSION,
                "envelope_group": ["bridge_id", "T_year", "parameter_set_id",
                                   "rain_pattern", "rain_policy", "dt_compute_min"],
                "display_precision": DISPLAY_PRECISION,
                "report_language": report_language(ctx)}

    def run(self, ctx: StageContext):
        qa = load_json(ctx.upstream("S11_validate", "qa_results.json"))
        statistics = read_csv_rows(ctx.upstream("S11_validate", "scenario_statistics.csv"))
        scenarios = read_csv_rows(resolve_upstream(ctx, "scenarios.csv"))
        parameters = read_csv_rows(resolve_upstream(ctx, "parameters.csv"))
        gis_path = resolve_upstream(ctx, "gis_parameters.csv", required=False)
        gis_rows = read_csv_rows(gis_path) if gis_path else []

        cases = []
        for row in statistics:
            case = dict(row)
            case["Qpeak_m3s"] = _num(row.get("Qpeak_m3s"))
            case["t_peak_min"] = _num(row.get("t_peak_min"))
            case["V_m3"] = _num(row.get("V_m3"))
            case["rain_mm"] = _num(row.get("rain_mm"))
            case["excess_mm"] = _num(row.get("excess_mm"))
            case["area_hms_input_km2"] = _num(row.get("area_hms_input_km2"))
            case["deviation_pct"] = _num(row.get("deviation_pct"))
            cases.append(case)
        # The deviation, the expected volume and the loss/net-rain numbers come
        # from the QA run, which is the only place where they were computed.
        by_case = {f"{item.get('scenario_id')}/{item.get('bridge_id')}": item
                   for item in qa.get("cases", [])}
        for case in cases:
            source = by_case.get(f"{case.get('scenario_id')}/{case.get('bridge_id')}", {})
            case["deviation_pct"] = _num(source.get("deviation_pct"))
            case["expected_volume_m3"] = _num(source.get("expected_volume_m3"))
            case["loss_mm"] = _num(source.get("loss_mm"))
            case["cn"] = _num(source.get("cn"))
            case["ia_mm"] = _num(source.get("ia_mm"))
            case["storage_mm"] = _num(source.get("storage_mm"))
            case["notes"] = source.get("notes", [])
            case["tie_range"] = source.get("peak_time_tie_range_min", [])
            case["missing_points"] = source.get("missing_points", [])
            case["truncated"] = source.get("truncated", False)
            case["data_type"] = source.get("data_type", "")
            case["source_file_sha256"] = source.get("source_file_sha256", "")

        parameter_set_id = qa.get("parameter_set_id", "")
        envelopes = build_envelopes(cases, scenarios, parameter_set_id, parameters)
        area_audit = build_area_audit(cases, parameters, gis_rows)

        input_files = []
        for stage, name in (("S05_characteristics", "gis_parameters.csv"),
                            ("S06_parameters", "parameters.csv"),
                            ("S07_rainfall", "scenarios.csv"),
                            ("S10_dss_extract", "series.csv")):
            path = resolve_upstream(ctx, name, required=False)
            if path is None:
                continue
            record = sha256_file(path)
            record.update({"stage": stage, "name": name,
                           "path": str(path.relative_to(ctx.layout.run_dir)).replace("\\", "/")})
            input_files.append(record)

        figures = figure_plan(cases, envelopes)
        meta = {
            "project_id": ctx.project_id,
            "run_id": ctx.layout.run_id,
            "generated": _now(),
            "report_language": report_language(ctx),
            "data_origin": data_origin(ctx),
            "parameter_set_id": parameter_set_id,
            "parameter_set_source": qa.get("parameter_set_source", ""),
            "policy_version": (qa.get("policy") or {}).get("version", ""),
            "policy_sha256": (qa.get("policy") or {}).get("sha256", ""),
            "qa_worst": qa.get("worst", ""),
            "qa_counts": qa.get("counts", {}),
            "project_name": ctx.config.get("name", ""),
            "crs": ctx.config.get("crs", ""),
        }
        payload = build_payload(meta=meta, cases=cases, envelopes=envelopes,
                                area_audit=area_audit, scenarios=scenarios,
                                parameters=parameters, qa=qa, input_files=input_files,
                                figures=figures, notes=report_notes(ctx, qa, cases),
                                manual_gates=manual_gates(ctx))
        payload["stage_checks"] = [{"id": item[0], "status": item[1], "detail": item[2]}
                                   for item in stage_checks(payload)]
        payload["counts"]["review_items"] += sum(
            1 for item in payload["stage_checks"] if item["status"] == "needs_review")
        tables = build_tables(payload, scenarios, parameters, area_audit)

        ctx.write_json("report_payload.json", payload)
        tables_dir = ctx.path("tables")
        tables_dir.mkdir(parents=True, exist_ok=True)
        for table_id, table in tables.items():
            ctx.write_json(f"tables/{table_id}.json", table)
        write_csv_rows(ctx.path("bridge_envelopes.csv"), envelopes, ENVELOPE_FIELDS)
        write_csv_rows(ctx.path("area_audit.csv"), area_audit, AREA_FIELDS)
        (ctx.path("auto_values.tex")).write_text(build_auto_values(payload), encoding="utf-8")
        ctx.write_json("checks.json", {"stage": self.name,
                                       "checks": [{"id": item[0], "status": item[1],
                                                   "detail": item[2]}
                                                  for item in stage_checks(payload)]})

    def verify(self, ctx: StageContext):
        path = ctx.path("report_payload.json")
        if not path.is_file():
            return [Check("report_payload_present", "fail", "缺少 report_payload.json")]
        payload = load_json(path)
        return [Check(item[0], item[1], item[2]) for item in stage_checks(payload)]


def stage_checks(payload):
    """The checks of S12, derived from the payload of this run."""
    envelopes = payload.get("envelopes", [])
    boundaries = [f"{item.get('bridge_id')}/T{float(item.get('T_year') or 0):g}"
                  for item in envelopes if item.get("at_scan_boundary") == "yes"]
    mixed = [f"{item.get('bridge_id')}/T{float(item.get('T_year') or 0):g}"
             for item in envelopes if item.get("envelope_evidence_status") != "complete"]
    audit = [row for row in payload.get("area_audit", [])
             if row.get("area_diagnostic_km2") is not None]
    statistics = payload.get("statistics", [])
    peak_only = [row for row in statistics if row.get("evidence_status") == "peak_only"]
    bad = [row for row in peak_only
           if row.get("t_peak_min") not in (None, "") or row.get("V_m3") not in (None, "")]
    return [
        ("envelope_scan_boundary", "needs_review" if boundaries else "pass",
         "以下包络的最大值落在已测试历时的边界，不能据此确定临界历时："
         + "、".join(boundaries)
         if boundaries else "各包络的最大值不位于扫描边界"),
        ("envelope_evidence_status", "needs_review" if mixed else "pass",
         "以下包络包含非完整案例：" + "、".join(mixed)
         if mixed else "各包络只由完整案例构成"),
        ("area_diagnostic_is_diagnostic_only", "pass",
         f"{len(audit)} 个案例给出诊断面积，已标注证据级别 diagnostic_only，"
         "不参与任何独立验证"),
        ("peak_only_has_no_volume", "fail" if bad else "pass",
         "存在 peak_only 案例仍带有峰时或洪量" if bad
         else f"{len(peak_only)} 个 peak_only 案例的峰时与洪量均为空"),
    ]


def report_language(ctx) -> str:
    """The report language. Only Chinese is implemented in the first phase."""
    language = str((ctx.config.get("report") or {}).get("language")
                   or ctx.config.get("report_language") or "zh").lower()
    if language not in ("zh", "zh-cn", "cn"):
        raise ContractError(f"一期只实现中文报告（report_language={language}）")
    return "zh"


def data_origin(ctx) -> str:
    """Where the numbers come from: a project run or a synthetic smoke test."""
    return str((ctx.config.get("report") or {}).get("data_origin") or "project")


def figure_plan(cases, envelopes):
    """The figures the report shows, with their captions.

    The captions repeat the numbers of the payload, so the figure caption and
    the body text can never disagree.
    """
    figures = [
        {"id": "rain", "file": "rain_hyetograph.pdf",
         "title_zh": "降雨过程",
         "source": "S07_rainfall/rain_<scenario>.csv"},
        {"id": "loss_excess", "file": "loss_excess.pdf",
         "title_zh": "损失与净雨划分",
         "source": "S11_validate/qa_results.json 的 balance 序列"},
        {"id": "hydrograph", "file": "hydrographs.pdf",
         "title_zh": "各桥流量过程",
         "source": "S10_dss_extract/series.csv"},
        {"id": "peak_duration", "file": "peak_duration.pdf",
         "title_zh": "洪峰—历时关系",
         "source": "S12_summarise/bridge_envelopes.csv"},
        {"id": "envelope", "file": "envelope.pdf",
         "title_zh": "已测试历时包络",
         "source": "S12_summarise/bridge_envelopes.csv"},
        {"id": "basin", "file": "basin_map.pdf",
         "title_zh": "流域与最长流路",
         "source": "S04_basins/basins.geojson、S05_characteristics/longest_path.geojson、"
                   "S03_outlets/outlets.csv"},
    ]
    for figure in figures:
        figure["caption_zh"] = f"{figure['title_zh']}（数据来源：{figure['source']}）"
        figure["label_ascii"] = figure["title_zh"]
    for figure in figures:
        if figure["id"] == "envelope" and envelopes:
            detail = "；".join(
                f"{item.get('bridge_id')}/T{item.get('T_year')}：包络洪峰 "
                f"{_text(item.get('Qpeak_envelope_m3s'), 2)} m³/s，控制历时候选 "
                f"{_text(item.get('controlling_D_min'), 0)} min"
                for item in envelopes)
            figure["caption_zh"] = (f"{figure['title_zh']}（{detail}）。"
                                    "数据来源：" + figure["source"])
        if figure["id"] == "hydrograph":
            truncated = [case for case in cases if case.get("truncated")]
            if truncated:
                figure["caption_zh"] = (
                    f"{figure['title_zh']}：虚线为时序被截断的案例（"
                    + "、".join(f"{case.get('scenario_id')}/{case.get('bridge_id')}"
                                for case in truncated)
                    + "），其洪量按完整时窗不成立；数据来源：" + figure["source"])
    return figures


def report_notes(ctx, qa, cases):
    """The assumptions and limits that the report states in the text."""
    notes = [
        "本报告的全部数值来自 report_payload.json（S12 生成），排版阶段不再计算任何数值。",
        "峰值与洪量：INST-VAL 用梯形积分、PER-AVER 用 ΣQ×区间秒数；缺测不按 0 处理，"
        "缺测案例的证据状态为 peak_only，峰时与洪量留空。",
        "水量核验：P ≈ Loss + Pe，V ≈ 1000·A·Pe，A 取实际送入 HMS 的面积"
        "（area_hms_input_km2）；诊断面积只作诊断列，不参与独立验证。",
        "SCS 净雨：先累计雨量再算累计净雨，初损只扣一次；差分得到时段净雨。",
        "历时包络只在同一参数版本、同一 T、同一雨型/雨量策略/计算步长下比较，"
        "是已测试历时的包络，不等于已确定的临界历时。",
        "数值与文案：内部保留导出精度，显示位数是排版约定，不代表测量精度；"
        "报告不给出水位、净空、冲刷或淹没结论。",
    ]
    for note in (ctx.config.get("report") or {}).get("notes", []) or []:
        notes.append(str(note))
    return notes


def manual_gates(ctx):
    """The decisions a human still has to make."""
    gates = [
        {"item": "控制历时", "detail": "包络给出的控制历时只是候选，边界工况需扩展历时扫描并人工确认。"},
        {"item": "采用面积", "detail": "GIS 几何面积与送入 HMS 的面积存在差异时，由人工确认采用值。"},
        {"item": "采用参数", "detail": "CN、Ia、Lag、PRF 与基流的采用值需人工确认（来源与状态见参数表）。"},
        {"item": "出口核定", "detail": "出口代表支沟还是主河断面由 S03 人工核定后进入 S04。"},
    ]
    for gate in (ctx.config.get("report") or {}).get("manual_gates", []) or []:
        gates.append({"item": str(gate.get("item", "")), "detail": str(gate.get("detail", ""))})
    return gates
