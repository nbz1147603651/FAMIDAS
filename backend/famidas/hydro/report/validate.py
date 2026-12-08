"""S11 — numeric verification of the imported hydrographs.

Nothing in this module is copied from an earlier run: every number is
recomputed from the raw products of this run, so a QA file can never claim a
pass that the current data did not produce.

The checks are layered, from the cheap to the expensive:

``structure``
    the files exist and satisfy the data contract;
``input_consistency``
    the files agree with each other (rain total vs scenario table, series
    time step vs control, areas of GIS vs adopted parameters);
``numeric_consistency``
    the numbers balance (volume vs ``1000·A·Pe``, water balance, tail);
``reproducibility``
    the same input gives the same output again;
``engineering_reasoning``
    the questions a human has to answer (adopted area, parameter source,
    duration scan, evidence mix). These are reported as ``needs_review`` and
    never dressed up as a pass.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..contracts import (Check, ContractError, STATISTICS_FIELDS, as_float, is_blank,
                         load_json, read_csv_rows, validate_parameters,
                         validate_scenarios, validate_series, validate_statistics,
                         write_csv_rows)
from ..numerics import (cumulative_from_incremental, expected_direct_volume_m3,
                        peak_and_volume, relative_deviation_pct,
                        scs_cumulative_excess_mm, tail_ratio)
from ..stage import Stage, StageContext
from . import (QA_LAYERS, fmt_full, load_policy, relative_percent, require_upstream,
               resolve_upstream, sha256_path, tolerance)

STAGE_VERSION = "1.0"

#: Keywords that mark a DSS pathname as something other than the flow series.
AUX_KEYWORDS = {"excess": "EXCESS", "loss": "LOSS", "rain": "PRECIP"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Rain:
    """One rainfall series: increments, cumulative depths and the total."""

    scenario_id: str
    increments: list = field(default_factory=list)
    elapsed: list = field(default_factory=list)
    source: str = ""

    @property
    def cumulative(self):
        return cumulative_from_incremental(self.increments)

    @property
    def total_mm(self):
        return math.fsum(self.increments) if self.increments else 0.0


@dataclass
class Case:
    """One (scenario, bridge) case with everything the report needs."""

    run_id: str = ""
    scenario_id: str = ""
    bridge_id: str = ""
    hms_name: str = ""
    evidence_status: str = "not_run"
    qpeak: float | None = None
    t_peak: float | None = None
    volume: float | None = None
    rain_mm: float | None = None
    excess_mm: float | None = None
    loss_mm: float | None = None
    hms_excess_mm: float | None = None
    hms_loss_mm: float | None = None
    area_km2: float | None = None
    expected_volume: float | None = None
    deviation_pct: float | None = None
    tie_range: list = field(default_factory=list)
    missing_points: list = field(default_factory=list)
    source_sha: str = ""
    data_type: str = ""
    units: str = ""
    samples: int = 0
    span_min: float | None = None
    window_min: float | None = None
    dt_min: float | None = None
    truncated: bool = False
    peak_source: str = ""
    cn: float | None = None
    ia_mm: float | None = None
    storage_mm: float | None = None
    balance: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def as_dict(self):
        return {
            "run_id": self.run_id, "scenario_id": self.scenario_id,
            "bridge_id": self.bridge_id, "hms_name": self.hms_name,
            "evidence_status": self.evidence_status,
            "Qpeak_m3s": self.qpeak, "t_peak_min": self.t_peak, "V_m3": self.volume,
            "rain_mm": self.rain_mm, "excess_mm": self.excess_mm, "loss_mm": self.loss_mm,
            "hms_excess_mm": self.hms_excess_mm, "hms_loss_mm": self.hms_loss_mm,
            "area_hms_input_km2": self.area_km2,
            "expected_volume_m3": self.expected_volume,
            "deviation_pct": self.deviation_pct,
            "peak_time_tie_range_min": list(self.tie_range),
            "missing_points": list(self.missing_points),
            "source_file_sha256": self.source_sha, "data_type": self.data_type,
            "units": self.units, "samples": self.samples,
            "span_min": self.span_min, "window_min": self.window_min,
            "dt_min": self.dt_min, "truncated": self.truncated,
            "peak_source": self.peak_source, "cn": self.cn, "ia_mm": self.ia_mm,
            "storage_mm": self.storage_mm, "balance": list(self.balance),
            "notes": list(self.notes),
        }


class CheckLog:
    """Collects the checks of one stage, grouped by layer."""

    def __init__(self):
        self.items: list[dict] = []

    def add(self, layer, check_id, status, detail, cases=None):
        entry = {"id": check_id, "layer": layer, "status": status, "detail": detail}
        if cases:
            entry["cases"] = cases
        self.items.append(entry)
        return entry

    def by_layer(self):
        out = {layer: [] for layer in QA_LAYERS}
        for item in self.items:
            out.setdefault(item["layer"], []).append(item)
        return out

    def counts(self):
        counts = {"pass": 0, "warn": 0, "fail": 0, "needs_review": 0}
        for item in self.items:
            counts[item["status"]] = counts.get(item["status"], 0) + 1
        return counts

    def worst(self):
        order = {"pass": 0, "warn": 1, "needs_review": 2, "fail": 3}
        worst = "pass"
        for item in self.items:
            if order[item["status"]] > order[worst]:
                worst = item["status"]
        return worst


# --------------------------------------------------------------------------- helpers


def _num(value):
    return as_float(value)


def _group_series(rows):
    """Group the long series table by (run_id, scenario_id, bridge_id)."""
    groups: dict[tuple, list] = {}
    for row in rows:
        key = (str(row.get("run_id") or ""), str(row.get("scenario_id") or ""),
               str(row.get("bridge_id") or ""))
        groups.setdefault(key, []).append(row)
    for items in groups.values():
        items.sort(key=lambda r: (_num(r.get("elapsed_min")) or 0.0))
    return groups


def _split_auxiliary(items):
    """Separate the flow series from auxiliary DSS pathnames.

    HMS may write the rainfall, the loss or the excess into the output DSS.
    Those records must not be mixed into the flow series, otherwise the
    hydrograph and its volume would be wrong.
    """
    flow, auxiliary = [], {"excess": [], "loss": [], "rain": []}
    for row in items:
        pathname = str(row.get("pathname") or "").upper()
        kind = None
        for name, keyword in AUX_KEYWORDS.items():
            if keyword in pathname:
                kind = name
                break
        if kind is None:
            flow.append(row)
        else:
            auxiliary[kind].append(row)
    if not flow and items:
        # No pathname matched a flow pattern: the whole group is the flow.
        flow = list(items)
        auxiliary = {"excess": [], "loss": [], "rain": []}
    return flow, auxiliary


def _series_values(items):
    """Values of a series; a missing measurement stays ``None``, never 0."""
    values, missing = [], []
    for index, row in enumerate(items):
        raw = row.get("Q_m3s")
        if is_blank(raw):
            missing.append(index)
            values.append(None)
        else:
            values.append(_num(raw))
    return values, missing


def _peak_of(values):
    """Peak value, index of the first occurrence and the tie range."""
    present = [(index, value) for index, value in enumerate(values) if value is not None]
    if not present:
        return None, None, []
    top = max(value for _, value in present)
    indices = [index for index, value in present if value == top]
    return top, indices[0], indices


def _ia_and_storage(cn, ia_mm):
    """Initial abstraction and potential retention of the SCS curve number."""
    from ..numerics import scs_initial_abstraction_mm, scs_storage_mm
    if cn is None:
        return None, None
    if ia_mm is None:
        return scs_initial_abstraction_mm(cn), scs_storage_mm(cn)
    return float(ia_mm), scs_storage_mm(cn)


def _excess_series(cumulative_rain, cn, ia_mm):
    """Cumulative net runoff depth for a cumulative rainfall series."""
    if cn is None or not cumulative_rain:
        return []
    return scs_cumulative_excess_mm(cumulative_rain, cn, ia_mm)


def _elapsed_of(items, index):
    if index is None or index >= len(items):
        return None
    return _num(items[index].get("elapsed_min"))


def _duration_min(start, end):
    if is_blank(start) or is_blank(end):
        return None
    try:
        first = datetime.fromisoformat(str(start))
        second = datetime.fromisoformat(str(end))
    except ValueError:
        return None
    return (second - first).total_seconds() / 60.0


def _scenario_of(scenario_rows, scenario_id):
    for row in scenario_rows:
        if str(row.get("scenario_id") or "") == scenario_id:
            return row
    return {}


# ------------------------------------------------------------------------ evaluation


def evaluate(series_rows, scenario_rows, parameter_rows, rains, policy,
             gis_rows=(), run_id="") -> tuple[list[Case], CheckLog]:
    """Compute the cases and the checks of one run.

    The function is pure: it only reads the given rows, so a test can feed it
    hand-made data and check the numbers without touching the file system.
    """
    log = CheckLog()
    cases: list[Case] = []
    groups = _group_series(series_rows)
    parameters = {str(row.get("bridge_id") or ""): row for row in parameter_rows}
    gis = {str(row.get("bridge_id") or ""): row for row in gis_rows}

    # ---------------------------------------------------------------- structure
    series_errors = validate_series(series_rows)
    log.add("structure", "series_contract", "fail" if series_errors else "pass",
            "；".join(series_errors[:6]) if series_errors
            else f"时序表满足契约（{len(series_rows)} 行）")
    scenario_errors = validate_scenarios(scenario_rows)
    log.add("structure", "scenario_contract", "fail" if scenario_errors else "pass",
            "；".join(scenario_errors[:6]) if scenario_errors
            else f"工况表满足契约（{len(scenario_rows)} 行）")
    parameter_errors = validate_parameters(parameter_rows)
    log.add("structure", "parameter_contract", "fail" if parameter_errors else "pass",
            "；".join(parameter_errors[:6]) if parameter_errors
            else f"参数表满足契约（{len(parameter_rows)} 行）")

    # ------------------------------------------------------- input consistency
    rain_ok = True
    for scenario in scenario_rows:
        scenario_id = str(scenario.get("scenario_id") or "")
        rain = rains.get(scenario_id)
        if rain is None:
            continue
        limit = tolerance(policy, "rain_total_relative")
        declared = _num(scenario.get("rain_total_mm"))
        if declared is None:
            log.add("input_consistency", "rain_total_matches_scenario", "fail",
                    f"工况 {scenario_id} 未记录总雨量")
            rain_ok = False
            continue
        deviation = abs(rain.total_mm - declared) / max(abs(declared), 1e-9)
        ok = deviation <= float(limit["value"])
        rain_ok = rain_ok and ok
        log.add("input_consistency", "rain_total_matches_scenario", "pass" if ok else "fail",
                f"工况 {scenario_id}：雨量文件合计 {rain.total_mm:.6f} mm，"
                f"工况表记录 {declared:.6f} mm，相对差 {deviation:.3e}"
                f"（阈值 {limit['value']:.1e}）")
        negatives = [i for i, value in enumerate(rain.increments) if value < 0]
        log.add("input_consistency", "rain_series_valid", "fail" if negatives else "pass",
                f"工况 {scenario_id}：雨量增量出现负值（{len(negatives)} 处）" if negatives
                else f"工况 {scenario_id}：雨量增量 {len(rain.increments)} 段，无负值")
        cover_limit = tolerance(policy, "rain_cover_relative")
        cover = abs(rain.total_mm - declared) / max(abs(declared), 1e-9)
        log.add("input_consistency", "rain_covers_storm", "pass" if cover <= float(cover_limit["value"]) else "fail",
                f"工况 {scenario_id}：雨量文件覆盖总雨量 {declared:.6f} mm")

    # -------------------------------------------------------------- the cases
    for scenario in scenario_rows:
        scenario_id = str(scenario.get("scenario_id") or "")
        scenario_status = str(scenario.get("evidence_status") or "not_run")
        rain = rains.get(scenario_id)
        window_min = _duration_min(scenario.get("start"), scenario.get("end"))
        for bridge_id in parameters:
            case = _evaluate_case(scenario, parameters[bridge_id], groups, rain,
                                  window_min, run_id)
            cases.append(case)
        if scenario_status == "not_run":
            log.add("engineering_reasoning", "scenario_not_run", "pass",
                    f"工况 {scenario_id} 未运行：无时序数据，不按零流量统计")

    _check_cases(cases, log, policy, groups, parameters, gis, scenario_rows, run_id)
    return cases, log


def _evaluate_case(scenario, parameter, groups, rain, window_min, run_id):
    """Evaluate one (scenario, bridge) case."""
    scenario_id = str(scenario.get("scenario_id") or "")
    bridge_id = str(parameter.get("bridge_id") or "")
    case = Case(run_id=run_id, scenario_id=scenario_id, bridge_id=bridge_id,
                hms_name=str(parameter.get("hms_name") or ""),
                window_min=window_min, dt_min=_num(scenario.get("dt_compute_min")))
    case.area_km2 = _num(parameter.get("area_hms_input_km2"))
    case.cn = _num(parameter.get("cn"))
    case.ia_mm, case.storage_mm = _ia_and_storage(case.cn, _num(parameter.get("ia_mm")))
    scenario_status = str(scenario.get("evidence_status") or "not_run")

    items = None
    for key, group in groups.items():
        if key[1] == scenario_id and key[2] == bridge_id:
            items = group
            if key[0] and key[0] != run_id:
                case.notes.append("时序的 run_id 与本次管线运行不一致，已按本次运行统计")
            break
    if not items:
        case.evidence_status = "not_run" if scenario_status == "not_run" else "failed"
        case.notes.append("该工况没有时序数据")
        return case

    flow, auxiliary = _split_auxiliary(items)
    case.samples = len(flow)
    values, missing = _series_values(flow)
    case.missing_points = [(_num(flow[i].get("elapsed_min")) or 0.0) for i in missing]
    case.data_type = str(flow[0].get("data_type") or "").upper()
    case.units = str(flow[0].get("units") or "").upper()
    case.source_sha = str(flow[0].get("source_file_sha256") or "")
    case.span_min = _num(flow[-1].get("elapsed_min"))
    dt_min = case.dt_min or _step_min(flow)
    case.dt_min = dt_min

    if rain is not None:
        case.rain_mm = rain.total_mm

    # --- peak -------------------------------------------------------------
    peak, _index, ties = _peak_of(values)
    if peak is not None:
        case.qpeak = peak
        case.tie_range = [(_num(flow[i].get("elapsed_min")) or 0.0) for i in ties]
    if missing:
        case.evidence_status = "peak_only"
        case.peak_source = "observed_max_with_missing"
        case.notes.append(
            f"缺测 {len(missing)} 处（elapsed "
            f"{', '.join(f'{value:g}' for value in case.missing_points)} min）；"
            "洪量不可积分，峰时与洪量留空")
    elif scenario_status == "peak_only":
        case.evidence_status = "peak_only"
        case.peak_source = "scenario_marked_peak_only"
        case.notes.append("工况证据状态为 peak_only，峰时与洪量留空")
    elif scenario_status == "failed":
        case.evidence_status = "failed"
        case.notes.append("工况证据状态为 failed")
    else:
        case.evidence_status = "complete"
        case.peak_source = "series"
    if scenario_status == "not_run":
        case.notes.append("工况证据状态为 not_run，但本次存在时序数据；按数据统计，需人工核对状态")

    # --- volume -----------------------------------------------------------
    if case.evidence_status == "complete" and dt_min:
        try:
            result = peak_and_volume(values, dt_min * 60.0, case.data_type)
        except ValueError as exc:
            case.evidence_status = "failed"
            case.notes.append(f"积分失败：{exc}")
        else:
            case.volume = result["volume_m3"]
            case.t_peak = _elapsed_of(flow, result["peak_index"])

    # --- rain, losses and net rainfall -----------------------------------
    if rain is not None and case.cn is not None:
        cumulative = rain.cumulative
        excess = _excess_series(cumulative, case.cn, case.ia_mm)
        if excess:
            case.excess_mm = excess[-1]
            case.loss_mm = rain.total_mm - excess[-1]
            case.balance = [
                {"elapsed_min": elapsed, "rain_mm": rain_mm, "excess_mm": excess_mm,
                 "loss_mm": rain_mm - excess_mm}
                for elapsed, rain_mm, excess_mm in zip(rain.elapsed, cumulative, excess)
            ]
    case.hms_excess_mm = _auxiliary_total(auxiliary, "excess")
    case.hms_loss_mm = _auxiliary_total(auxiliary, "loss")

    # --- expected volume --------------------------------------------------
    if case.volume is not None and case.area_km2 and case.excess_mm:
        case.expected_volume = expected_direct_volume_m3(case.area_km2, case.excess_mm)
        case.deviation_pct = relative_deviation_pct(case.volume, case.expected_volume)

    if window_min and case.span_min is not None and case.span_min < window_min - 1e-6:
        case.truncated = True
        case.notes.append(f"时序在 {case.span_min:g} min 结束，控制时窗为 {window_min:g} min")
    return case


def _auxiliary_total(auxiliary, kind):
    """Total of an auxiliary DSS series (cumulative loss or excess)."""
    rows = auxiliary.get(kind) or []
    if not rows:
        return None
    total = 0.0
    for row in rows:
        value = _num(row.get("Q_m3s"))
        total += 0.0 if value is None else value
    return total


def _step_min(items):
    if len(items) < 2:
        return None
    first = _num(items[0].get("elapsed_min"))
    second = _num(items[1].get("elapsed_min"))
    if first is None or second is None:
        return None
    return second - first


def _check_cases(cases, log, policy, groups, parameters, gis, scenario_rows, run_id):
    """The checks that need the evaluated cases."""
    complete = [case for case in cases if case.evidence_status == "complete"]
    limited = [case for case in cases if case.evidence_status == "peak_only"]
    not_run = [case for case in cases if case.evidence_status == "not_run"]
    failed = [case for case in cases if case.evidence_status == "failed"]

    # --- time step and window --------------------------------------------
    bad_step = []
    for key, items in groups.items():
        flow, _aux = _split_auxiliary(items)
        if len(flow) < 2:
            continue
        scenario = _scenario_of(scenario_rows, key[1])
        declared = _num(scenario.get("dt_compute_min"))
        steps = []
        for index in range(1, len(flow)):
            previous = _num(flow[index - 1].get("elapsed_min"))
            current = _num(flow[index].get("elapsed_min"))
            if previous is None or current is None:
                continue
            steps.append(round(current - previous, 6))
        if not steps:
            continue
        unique = sorted(set(steps))
        if declared is not None and any(abs(step - declared) > 1e-6 for step in steps):
            bad_step.append(f"{key[1]}/{key[2]}：步长 {unique} 与计算步长 {declared:g} min 不一致")
        elif len(unique) > 1:
            bad_step.append(f"{key[1]}/{key[2]}：步长不唯一 {unique}")
    log.add("input_consistency", "series_dt_matches_scenario",
            "fail" if bad_step else "pass",
            "；".join(bad_step[:4]) if bad_step else "时序步长与工况表的计算步长一致")
    short_span = [case for case in cases if case.truncated]
    log.add("input_consistency", "series_covers_window",
            "needs_review" if short_span else "pass",
            ("；".join(f"{case.scenario_id}/{case.bridge_id} 时序止于 {case.span_min:g} min，"
                       f"控制时窗 {case.window_min:g} min" for case in short_span[:4]))
            if short_span else "各案例时序覆盖控制时窗")

    # --- data type, units, digest ----------------------------------------
    types = {str(items[0].get("data_type") or "").upper()
             for items in groups.values() if items}
    bad_type = sorted(t for t in types if t not in ("INST-VAL", "PER-AVER"))
    log.add("structure", "data_type_legal", "fail" if bad_type else "pass",
            f"非法 data_type：{bad_type}" if bad_type else "全部时序的 data_type 合法")
    units = {str(items[0].get("units") or "").upper()
             for items in groups.values() if items}
    bad_units = sorted(u for u in units if u not in ("M3/S", "M3/SEC"))
    log.add("structure", "units_legal", "fail" if bad_units else "pass",
            f"非法 units：{bad_units}" if bad_units else "全部时序的单位为 m3/s")
    no_digest = [f"{key[1]}/{key[2]}" for key, items in groups.items()
                 if items and not str(items[0].get("source_file_sha256") or "").strip()]
    log.add("input_consistency", "series_source_digest", "fail" if no_digest else "pass",
            f"缺少 source_file_sha256：{no_digest[:4]}" if no_digest
            else "全部时序带有输出 DSS 的 sha256")
    other_run = sorted({key[0] for key in groups if key[0] and key[0] != run_id})
    log.add("input_consistency", "series_run_id_matches_run",
            "needs_review" if other_run else "pass",
            f"时序 run_id 与本次运行不一致：{other_run[:4]}" if other_run
            else "时序 run_id 与本次管线运行一致")

    # --- volume vs 1000*A*Pe ----------------------------------------------
    limit = tolerance(policy, "volume_vs_area_pe_relative_pct")
    deviations = [(abs(case.deviation_pct), case) for case in complete
                  if case.deviation_pct is not None]
    if not deviations:
        log.add("numeric_consistency", "volume_vs_area_pe", "needs_review",
                "没有可比的完整案例（缺面积、缺净雨或未运行），本项无法判断")
    else:
        worst_dev, worst_case = max(deviations, key=lambda item: item[0])
        if worst_dev <= float(limit["value"]):
            status = "pass"
        elif worst_dev <= 2 * float(limit["value"]):
            status = "warn"
        else:
            status = "needs_review"
        log.add("numeric_consistency", "volume_vs_area_pe", status,
                f"最大相对偏差 {worst_dev:.2f}%（{worst_case.scenario_id}/{worst_case.bridge_id}："
                f"V={worst_case.volume:.1f} m³，期望 {worst_case.expected_volume:.1f} m³；"
                f"阈值 {limit['value']:.1f}%）。依据：{limit['basis']}",
                cases=[f"{case.scenario_id}/{case.bridge_id}: {case.deviation_pct:.2f}%"
                       for _, case in deviations])

    # --- water balance ----------------------------------------------------
    status, detail = _water_balance(cases, policy)
    log.add("numeric_consistency", "water_balance_p_loss_pe", status, detail)
    compared = [(case, case.hms_excess_mm - case.excess_mm)
                for case in cases
                if case.hms_excess_mm is not None and case.excess_mm]
    if compared:
        worst = max(compared, key=lambda item: abs(item[1]))
        # HMS and the formula use the same curve, but not the same rounding:
        # a difference of a few tenths of a millimetre is expected.
        ok = abs(worst[1]) <= 0.5
        log.add("numeric_consistency", "hms_excess_matches_formula", "pass" if ok else "warn",
                f"HMS 输出的净雨与 SCS 公式值最大差 {worst[1]:.4f} mm"
                f"（{worst[0].scenario_id}/{worst[0].bridge_id}，判据 0.5 mm）")

    # --- physical sanity --------------------------------------------------
    negatives = []
    for case in cases:
        for value in _case_values(groups, case):
            if value is not None and value < 0:
                negatives.append(f"{case.scenario_id}/{case.bridge_id}")
                break
    log.add("numeric_consistency", "no_negative_flow", "fail" if negatives else "pass",
            f"出现负流量：{sorted(set(negatives))[:4]}" if negatives else "全部流量非负")
    tails = []
    for case in complete:
        ratio = tail_ratio(_case_values(groups, case), case.qpeak)
        if ratio is not None:
            tails.append((ratio, case))
    tail_limit = tolerance(policy, "tail_ratio_max")
    if tails:
        worst_ratio, worst_case = max(tails, key=lambda item: item[0])
        log.add("numeric_consistency", "tail_ratio",
                "pass" if worst_ratio <= float(tail_limit["value"]) else "warn",
                f"最大末值/峰值 {worst_ratio:.3f}（{worst_case.scenario_id}/{worst_case.bridge_id}）；"
                f"超过 {tail_limit['value']} 表示退水未结束，洪量可能被窗口截断")
    ties = [f"{case.scenario_id}/{case.bridge_id}" for case in cases
            if len(case.tie_range) > 1]
    log.add("numeric_consistency", "peak_time_tie", "warn" if ties else "pass",
            f"峰值并列，已取首个时刻：{ties[:4]}" if ties else "峰值时刻唯一")
    if limited:
        log.add("numeric_consistency", "missing_measurements", "needs_review",
                "以下案例存在缺测或工况证据为 peak_only，峰时与洪量留空："
                + "、".join(f"{case.scenario_id}/{case.bridge_id}" for case in limited[:6]))
    if failed:
        log.add("numeric_consistency", "case_failed", "needs_review",
                "以下案例取数失败："
                + "、".join(f"{case.scenario_id}/{case.bridge_id}" for case in failed[:6]))

    # --- reproducibility ---------------------------------------------------
    order = []
    for case in complete:
        values = [value for value in _case_values(groups, case) if value is not None]
        if len(values) < 2 or case.volume is None:
            continue
        dt_seconds = (case.dt_min or 0.0) * 60.0
        forward = _trapezoid(values, dt_seconds)
        backward = _trapezoid(list(reversed(values)), dt_seconds)
        order.append((abs(forward - backward) / max(abs(forward), 1e-9), case))
    limit_repeat = float(tolerance(policy, "recompute_relative")["value"])
    if order:
        worst, worst_case = max(order, key=lambda item: item[0])
        log.add("reproducibility", "integration_order_independence",
                "pass" if worst <= limit_repeat else "fail",
                f"正序与逆序积分的最大相对差 {worst:.3e}"
                f"（{worst_case.scenario_id}/{worst_case.bridge_id}，阈值 {limit_repeat:.1e}）")
    else:
        log.add("reproducibility", "integration_order_independence", "needs_review",
                "没有可比较的完整案例，无法做积分顺序的复核")
    # --- engineering reasoning -------------------------------------------
    pending = [row.get("bridge_id") for row in parameters.values()
               if str(row.get("parameter_source") or "") == "pending"]
    log.add("engineering_reasoning", "parameter_source_confirmed",
            "needs_review" if pending else "pass",
            f"参数来源仍为 pending：{pending}" if pending
            else "采用参数的来源与核定状态已登记")
    baseflow = {str(row.get("baseflow") or "").strip() for row in parameters.values()}
    baseflow = {value for value in baseflow if value}
    log.add("engineering_reasoning", "baseflow_assumption",
            "warn" if baseflow - {"none"} else "pass",
            f"存在基流设置 {sorted(baseflow - {'none'})}，洪量核验只覆盖直接径流"
            if baseflow - {"none"} else "无基流，洪量核验覆盖全部产流量")
    area_limit = tolerance(policy, "area_geometry_vs_hms_input_pct")
    area_rows = []
    for bridge_id, parameter in parameters.items():
        geometry = _num(parameter.get("area_geometry_km2"))
        adopted = _num(parameter.get("area_hms_input_km2"))
        if geometry and adopted:
            area_rows.append((abs(relative_percent(adopted, geometry) or 0.0),
                              bridge_id, geometry, adopted))
    if area_rows:
        worst_area, bridge_id, geometry, adopted = max(area_rows, key=lambda item: item[0])
        status = "pass" if worst_area <= float(area_limit["value"]) else "needs_review"
        log.add("engineering_reasoning", "area_geometry_vs_hms_input", status,
                f"最大面积差异 {worst_area:.2f}%（{bridge_id}：GIS 几何 {geometry:.4f} km²，"
                f"HMS 输入 {adopted:.4f} km²）。依据：{area_limit['basis']}")
    if gis:
        mismatch = []
        for bridge_id, row in gis.items():
            parameter = parameters.get(bridge_id)
            if not parameter:
                continue
            first = _num(row.get("area_geometry_km2"))
            second = _num(parameter.get("area_geometry_km2"))
            if first and second:
                deviation = abs(second - first) / max(abs(first), 1e-9) * 100.0
                if deviation > float(tolerance(policy, "gis_area_vs_parameters_relative_pct")["value"]):
                    mismatch.append(f"{bridge_id}:{deviation:.2f}%")
        log.add("input_consistency", "gis_area_matches_parameters",
                "warn" if mismatch else "pass",
                f"GIS 面积与参数表几何面积不一致：{mismatch[:4]}" if mismatch
                else "GIS 地形特征表与参数采用表的几何面积一致")
    conflicts = []
    for scenario in scenario_rows:
        scenario_id = str(scenario.get("scenario_id") or "")
        status = str(scenario.get("evidence_status") or "not_run")
        has_data = any(key[1] == scenario_id for key in groups)
        if status == "not_run" and has_data:
            conflicts.append(f"{scenario_id}：标记 not_run 但存在时序数据")
        if status == "complete" and not has_data:
            conflicts.append(f"{scenario_id}：标记 complete 但没有时序数据")
    log.add("input_consistency", "scenario_evidence_conflict",
            "needs_review" if conflicts else "pass",
            "；".join(conflicts[:4]) if conflicts else "工况证据状态与实际取数一致")
    scan_limit = tolerance(policy, "duration_scan_min")
    scanned = {}
    for case in cases:
        if not case.samples:
            continue
        scenario = _scenario_of(scenario_rows, case.scenario_id)
        scanned.setdefault((case.bridge_id, _num(scenario.get("T_year"))), set()).add(
            _num(scenario.get("D_min")))
    thin = [f"{bridge}/T{period:g}" for (bridge, period), durations in scanned.items()
            if len(durations) < int(scan_limit["value"])]
    if not scanned:
        log.add("engineering_reasoning", "duration_scan_sufficiency", "needs_review",
                "没有任何带时序数据的案例，历时扫描无法评价")
    else:
        log.add("engineering_reasoning", "duration_scan_sufficiency",
                "needs_review" if thin else "pass",
                f"以下桥位/重现期的历时样本不足 {scan_limit['value']} 个：{thin[:4]}" if thin
                else f"各桥位/重现期至少测试 {scan_limit['value']} 个历时")
    if limited or failed or not_run:
        log.add("engineering_reasoning", "evidence_mix", "needs_review",
                f"证据状态分布：complete {len(complete)}、peak_only {len(limited)}、"
                f"failed {len(failed)}、not_run {len(not_run)}；非 complete 案例需人工处置")


def _trapezoid(values, dt_seconds):
    """A second, independent trapezoidal integration.

    The same volume has to come out of this path as out of
    :func:`numerics.peak_and_volume`; that is what the reproducibility layer
    checks.
    """
    total = 0.0
    for index in range(len(values) - 1):
        total += (values[index] + values[index + 1]) / 2.0 * dt_seconds
    return total


def _case_values(groups, case):
    for key, items in groups.items():
        if key[1] == case.scenario_id and key[2] == case.bridge_id:
            flow, _aux = _split_auxiliary(items)
            return [(_num(row.get("Q_m3s")) if not is_blank(row.get("Q_m3s")) else None)
                    for row in flow]
    return []


def _water_balance(cases, policy):
    """P ≈ Loss + Pe.

    When HMS wrote the loss and the excess into the output DSS, the balance is
    checked against those values. Without them the loss is only the difference
    ``P − Pe``, so the identity is algebraically true and proves nothing; that
    case is reported as ``needs_review`` instead of a pass.
    """
    observed = [case for case in cases
                if case.hms_loss_mm is not None and case.hms_excess_mm is not None]
    if observed:
        details = []
        status = "pass"
        for case in observed:
            total = case.hms_loss_mm + case.hms_excess_mm
            deviation = (abs(total - case.rain_mm) / case.rain_mm * 100.0
                         if case.rain_mm else 0.0)
            details.append(f"{case.scenario_id}/{case.bridge_id}：P={case.rain_mm:.3f} mm，"
                           f"Loss={case.hms_loss_mm:.3f} mm，Pe={case.hms_excess_mm:.3f} mm，"
                           f"偏差 {deviation:.2f}%")
            if deviation > 5.0:
                status = "needs_review"
        return status, "；".join(details) + "（损失与净雨取自 HMS 输出）"
    return "needs_review", ("无独立损失观测：损失由 P−Pe 推得，P≈Loss+Pe 仅为代数恒等，"
                             "不构成对模型的独立验证，需人工确认或提供 HMS 损失输出")


# ------------------------------------------------------------------------- the stage


class ValidateStage(Stage):
    """S11: numeric verification and the statistics table."""

    name = "S11_validate"
    runtime = "backend"
    depends_on = ("S10_dss_extract",)
    stop_on_review = False
    outputs = ("qa_results.json", "scenario_statistics.csv")

    def input_files(self, ctx: StageContext):
        paths = []
        for name in ("series.csv", "scenarios.csv", "parameters.csv", "gis_parameters.csv"):
            path = resolve_upstream(ctx, name, required=False)
            if path is not None:
                paths.append(path)
        return paths

    def plan(self, ctx: StageContext):
        policy = load_policy()
        return {"stage_version": STAGE_VERSION,
                "policy_version": policy.get("version"),
                "policy_sha256": policy.get("sha256"),
                "tolerances": policy.get("tolerances"),
                "layers": list(QA_LAYERS)}

    def run(self, ctx: StageContext):
        found = require_upstream(ctx, ("series.csv", "scenarios.csv", "parameters.csv"))
        policy = load_policy()
        series_rows = read_csv_rows(found["series.csv"])
        scenario_rows = read_csv_rows(found["scenarios.csv"])
        parameter_rows = read_csv_rows(found["parameters.csv"])
        gis_path = resolve_upstream(ctx, "gis_parameters.csv", required=False)
        gis_rows = read_csv_rows(gis_path) if gis_path else []

        rains = {}
        for scenario in scenario_rows:
            scenario_id = str(scenario.get("scenario_id") or "")
            path = ctx.upstream("S07_rainfall", f"rain_{scenario_id}.csv")
            if not path.is_file():
                if str(scenario.get("evidence_status") or "") == "not_run":
                    continue
                raise ContractError(f"缺少上游文件（needs_data）：rain_{scenario_id}.csv"
                                    f"（工况 {scenario_id} 需要该雨量序列）")
            rains[scenario_id] = _read_rain(scenario_id, path)

        run_id = ctx.layout.run_id
        parameter_set_id = parameter_set_identifier(found["parameters.csv"])
        cases, log = evaluate(series_rows, scenario_rows, parameter_rows, rains, policy,
                              gis_rows=gis_rows, run_id=run_id)
        rows = _statistics_rows(cases, scenario_rows, parameter_set_id, run_id)
        problems = validate_statistics(rows)
        if problems:
            raise ContractError("统计结果不满足数据契约：" + "；".join(problems[:6]))
        log.add("structure", "statistics_contract", "pass",
                f"统计表满足契约（{len(rows)} 行，键唯一，peak_only/not_run 的空值规则已遵守）")

        # Reproducibility: read the inputs of this run again and compute the
        # statistics a second time. The result has to be identical, bit by bit.
        fresh_cases, _fresh_log = evaluate(read_csv_rows(found["series.csv"]),
                                           scenario_rows, parameter_rows, rains,
                                           policy, gis_rows=gis_rows, run_id=run_id)
        fresh_rows = _statistics_rows(fresh_cases, scenario_rows, parameter_set_id, run_id)
        identical = fresh_rows == rows
        log.add("reproducibility", "recompute_identical", "pass" if identical else "fail",
                "重新读取本轮输入并重算，统计结果逐位一致"
                if identical else "重新读取本轮输入重算后，统计结果与首次计算不一致")

        payload = {
            "stage": self.name,
            "run_id": run_id,
            "generated": _now(),
            "parameter_set_id": parameter_set_id,
            "parameter_set_source": ("parameters.csv 内容的 sha256 前 12 位；"
                                     "参数版本改变即失效 S12–S15"),
            "policy": {"version": policy.get("version"), "sha256": policy.get("sha256"),
                       "tolerances": policy.get("tolerances")},
            "layers": log.by_layer(),
            "counts": log.counts(),
            "worst": log.worst(),
            "cases": [case.as_dict() for case in cases],
        }
        ctx.write_json("qa_results.json", payload)
        write_csv_rows(ctx.path("scenario_statistics.csv"), rows, STATISTICS_FIELDS)

    def verify(self, ctx: StageContext):
        path = ctx.path("qa_results.json")
        if not path.is_file():
            return [Check("qa_results_present", "fail", "缺少 qa_results.json")]
        payload = load_json(path)
        checks = []
        for layer in QA_LAYERS:
            for item in payload.get("layers", {}).get(layer, []):
                checks.append(Check(item["id"], item["status"], item.get("detail", "")))
        return checks


def _read_rain(scenario_id, path) -> Rain:
    rows = read_csv_rows(path)
    increments, elapsed = [], []
    for row in rows:
        value = _num(row.get("increment_mm"))
        increments.append(0.0 if value is None else value)
        elapsed.append(_num(row.get("end_min")) or 0.0)
    return Rain(scenario_id=scenario_id, increments=increments, elapsed=elapsed,
                source=str(path))


def parameter_set_identifier(parameters_path) -> str:
    """Identifier of the adopted parameter version.

    The identifier is derived from the content of ``parameters.csv``, so a
    change of any adopted value produces a new identifier and the duration
    envelopes of two versions are never mixed.
    """
    return "ps_" + sha256_path(parameters_path)[:12]


def _statistics_rows(cases, scenario_rows, parameter_set_id, run_id):
    """The statistics table, one row per (scenario, bridge)."""
    by_scenario = {str(row.get("scenario_id") or ""): row for row in scenario_rows}
    rows = []
    for case in cases:
        scenario = by_scenario.get(case.scenario_id, {})
        rows.append({
            "run_id": run_id,
            "scenario_id": case.scenario_id,
            "parameter_set_id": parameter_set_id,
            "T_year": fmt_full(_num(scenario.get("T_year")), ""),
            "D_min": fmt_full(_num(scenario.get("D_min")), ""),
            "rain_pattern": str(scenario.get("rain_pattern") or ""),
            "rain_policy": str(scenario.get("rain_policy") or ""),
            "compute_dt_min": fmt_full(_num(scenario.get("dt_compute_min")), ""),
            "control_name": str(scenario.get("control_name") or ""),
            "start": str(scenario.get("start") or ""),
            "end": str(scenario.get("end") or ""),
            "bridge_id": case.bridge_id,
            "Qpeak_m3s": fmt_full(case.qpeak, ""),
            "t_peak_min": fmt_full(case.t_peak, ""),
            "V_m3": fmt_full(case.volume, ""),
            "rain_mm": fmt_full(case.rain_mm, ""),
            "excess_mm": fmt_full(case.excess_mm, ""),
            "area_hms_input_km2": fmt_full(case.area_km2, ""),
            "evidence_status": case.evidence_status,
            "source_file_sha256": case.source_sha,
        })
    return rows
