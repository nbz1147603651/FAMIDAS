"""Stages S06 - S10 of the hydrology module (the HEC-HMS side).

The chain is::

    S06 参数采用 -> S07 降雨工况 -> S08 工程生成 -> S09 HMS 计算 -> S10 DSS 取数

Every stage writes only inside its own directory, reads upstream products
through :meth:`StageContext.upstream` and returns checks.  A stage that
cannot produce a trustworthy product raises instead of degrading: an old
result is never presented as a new one.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from pathlib import Path

from ..contracts import (Check, ContractError, PARAMETER_FIELDS, SCENARIO_FIELDS,
                         SERIES_FIELDS, as_float, as_int, dump_json,
                         is_auxiliary_series_row, load_json, read_csv_rows,
                         require_valid, sha256_file, validate_parameters,
                         validate_scenarios, validate_series, write_csv_rows)
from ..numerics import (design_depth_mm, interval_end_times,
                        scs_initial_abstraction_mm, uniform_increments)
from ..stage import Stage
from . import dss, launcher, project_writer as pw

#: Name of the basin model that holds one subbasin per bridge.
BASIN_NAME = "Bridge_Basin"

#: Order in which the sources of an adopted value are ranked (worst first).
_SOURCE_RANK = {"pending": 0, "derived_uncalibrated": 1, "inherited": 2,
                "user_input": 3, "gis_derived": 4}

#: Reference date of the HEC-DSS time scale (minutes since 31Dec1899 00:00).
DSS_EPOCH = datetime(1899, 12, 31)


def _dss_minutes(moment):
    return int((moment - DSS_EPOCH).total_seconds() // 60)


def _worst_source(sources):
    """The most cautious source of a row: a derived value outranks a user value."""
    worst = "gis_derived"
    for source in sources:
        if _SOURCE_RANK.get(source, 5) < _SOURCE_RANK[worst]:
            worst = source
    return worst


def _tc_minutes(length_m, slope_m_m, method):
    """Time of concentration in minutes for the declared method.

    Kirpich and Bransby-Williams are the two methods this module can derive;
    ``usbr`` and ``custom`` are refused instead of being guessed, because a
    wrong number would be indistinguishable from a calibrated one later on.
    """
    if length_m is None or length_m <= 0:
        raise ContractError("Tc 公式需要最长流路长度（缺值不能按 0 处理）")
    if slope_m_m is None or slope_m_m <= 0:
        raise ContractError("Tc 公式需要路径纵坡（缺值不能按 0 处理）")
    if method == "kirpich":
        return 0.0195 * (length_m ** 0.77) * (slope_m_m ** -0.385)
    if method == "bransby_williams":
        return 0.607 * (length_m ** 0.473) * (slope_m_m ** -0.317)
    if method == "custom":
        raise ContractError("custom Tc 必须由用户给出 tc 表，模块不自行推导")
    raise ContractError(f"暂不支持的 Tc 方法：{method}")


def _time_of_concentration(bridge_id, transform, geom, config):
    """Tc of one bridge, in minutes."""
    method = transform.get("tc_method")
    if method == "custom":
        table = (config.get("hydro", {}).get("transform", {}).get("tc_table") or {})
        value = as_float(table.get(bridge_id))
        if value is None:
            raise ContractError(f"桥位 {bridge_id} 缺少 custom Tc 值")
        return value
    length = as_float(geom.get("longest_path_m"))
    slope = as_float(geom.get("path_slope_m_m"))
    return _tc_minutes(length, slope, method)


def _scenario_names(return_period, duration_min, window_min, dt_compute):
    """The naming convention the report side joins on.

    ``control_name`` spells the simulation window in whole hours when it is a
    whole number of hours and in minutes otherwise, so the name always matches
    the ASCII identifier contract ``[A-Za-z][A-Za-z0-9_]{0,63}`` (a float such
    as ``36.0`` would put a dot into the HMS name).
    """
    suffix = f"T{int(return_period)}_D{int(duration_min):03d}"
    window = int(window_min)
    span = f"{window // 60}h" if window % 60 == 0 else f"{window}min"
    return {
        "scenario_id": suffix,
        "gage_name": f"P_{suffix}",
        "met_name": f"Met_{suffix}",
        "run_name": f"R_{suffix}",
        "control_name": f"C_{span}_{dt_compute}min",
        "basin_name": BASIN_NAME,
    }


def _rainfall_matrix(rainfall):
    """``[(T_year, D_min, rain_total_mm, base_depth_mm, factor, full_depth_mm)]``.

    The basic relation ``a*T**b_T*D**b_D`` (without the increment factor),
    the increment factor, the full precision formula value and the depth that
    is really fed into HEC-HMS are kept apart so that a reviewer can see
    that the factor is applied exactly once.
    """
    mode = rainfall.get("mode")
    if mode == "formula":
        formula = rainfall.get("formula") or {}
        a = float(formula["a"])
        b_t = float(formula["b_T"])
        b_d = float(formula["b_D"])
        factor = float(formula.get("factor", 1.0) or 1.0)
        out = []
        for period in rainfall.get("return_periods") or []:
            for duration in rainfall.get("durations_min") or []:
                base = a * (int(period) ** b_t) * (int(duration) ** b_d)
                full = factor * base
                canonical = design_depth_mm(int(period), int(duration), formula)
                if not math.isclose(full, canonical, rel_tol=1e-9, abs_tol=1e-9):
                    raise ContractError(
                        "雨量公式结果不一致（增量因子被重复乘入）："
                        f"{full} != {canonical}")
                out.append((int(period), int(duration), full, base, factor, full))
        return out
    depths = rainfall.get("depths") or []
    return [(int(item["T_year"]), int(item["D_min"]), float(item["rain_total_mm"]),
             None, None, None) for item in depths]


# --------------------------------------------------------------------- S06


class S06ParametersStage(Stage):
    """Merge the GIS geometry with the user's hydrologic parameters.

    The GIS geometry never overwrites an adopted value: an adopted area in
    the project configuration wins over the catchment area of S05, and the
    origin of every single value is written to ``parameter_sources.json``.
    """

    name = "S06_parameters"
    runtime = "backend"
    depends_on = ("S05_characteristics",)
    stop_on_review = True
    outputs = ("parameters.csv", "parameter_sources.json")

    def input_files(self, ctx):
        path = ctx.upstream("S05_characteristics", "gis_parameters.csv")
        return [path] if path.is_file() else []

    def plan(self, ctx):
        hydro = ctx.config.get("hydro") or {}
        return {
            "loss": hydro.get("loss"),
            "transform": hydro.get("transform"),
            "baseflow": hydro.get("baseflow"),
            "adopted_area_km2": hydro.get("adopted_area_km2"),
            "bridges": [{"bridge_id": row["bridge_id"],
                         "active": row.get("active"),
                         "review_status": row.get("review_status")}
                        for row in ctx.active_bridges()],
        }

    def run(self, ctx):
        gis_rows = read_csv_rows(ctx.upstream("S05_characteristics", "gis_parameters.csv"))
        gis = {str(row.get("bridge_id")): row for row in gis_rows}
        config = ctx.config
        hydro = config.get("hydro") or {}
        loss = hydro.get("loss") or {}
        transform = hydro.get("transform") or {}
        baseflow = hydro.get("baseflow") or {}
        adopted_areas = hydro.get("adopted_area_km2") or {}

        rows, sources, review_pending = [], {}, []
        for bridge in ctx.active_bridges():
            bridge_id = str(bridge["bridge_id"])
            geom = gis.get(bridge_id)
            if geom is None:
                raise ContractError(f"上游 S05 没有桥位 {bridge_id} 的地形参数")
            row, detail = self._adopt(bridge, geom, loss, transform, baseflow,
                                      adopted_areas, config)
            rows.append(row)
            sources[bridge_id] = detail
            if str(bridge.get("review_status") or "pending") != "checked":
                review_pending.append(bridge_id)

        write_csv_rows(ctx.path("parameters.csv"), rows, PARAMETER_FIELDS)
        dump_json(ctx.path("parameter_sources.json"), {
            "schema_version": "1.0",
            "generated": datetime.now().isoformat(timespec="seconds"),
            "rule": ("GIS 几何参数只作为几何来源，不覆盖采用参数；"
                     "CN/Ia/Lag/PRF/基流必须有用户来源"),
            "sources": sources,
            "pending_review": review_pending,
        })

    def _adopt(self, bridge, geom, loss, transform, baseflow, adopted_areas, config):
        bridge_id = str(bridge["bridge_id"])
        values = {field: "" for field in PARAMETER_FIELDS}
        detail = {}

        def put(field, value, source, origin):
            values[field] = "" if value is None else value
            detail[field] = {"value": values[field], "source": source, "origin": origin}

        values["bridge_id"] = bridge_id
        values["hms_name"] = bridge.get("hms_name") or pw.element_name(bridge_id)
        detail["bridge_id"] = {"value": bridge_id, "source": "user_input",
                               "origin": "bridges.csv"}
        detail["hms_name"] = {"value": values["hms_name"], "source": "user_input",
                              "origin": "bridges.csv"}

        for field in ("area_geometry_km2", "longest_path_m", "path_status",
                      "z_up_m", "z_out_m", "path_slope_m_m", "basin_slope_pct",
                      "z_min_m", "z_mean_m", "z_max_m", "area_basis"):
            put(field, geom.get(field), "gis_derived", "S05 gis_parameters.csv")

        # ---- adopted area: the user wins over the GIS geometry -----------
        user_area = None
        if isinstance(adopted_areas, dict):
            user_area = adopted_areas.get(bridge_id)
        else:
            user_area = adopted_areas
        if as_float(user_area) is not None:
            put("area_hms_input_km2", float(user_area), "user_input",
                "hydro.adopted_area_km2")
            values["area_basis"] = "user_adopted"
        else:
            put("area_hms_input_km2", as_float(geom.get("area_geometry_km2")),
                "gis_derived", "S05 area_geometry_km2")

        # ---- curve number ------------------------------------------------
        cn = None
        if loss.get("cn_mode") == "uniform":
            cn = as_float(loss.get("cn"))
            cn_origin = "hydro.loss.cn"
        elif loss.get("cn_mode") == "table":
            cn = as_float((loss.get("cn_table") or {}).get(bridge_id))
            cn_origin = "hydro.loss.cn_table"
        else:
            cn_origin = "hydro.loss.cn_mode"
        put("cn", cn, "user_input" if cn is not None else "pending", cn_origin)

        # ---- initial abstraction ------------------------------------------
        ia = loss.get("ia")
        if ia == "auto_0.2S" and cn is not None:
            put("ia_mm", round(scs_initial_abstraction_mm(cn), 4),
                "derived_uncalibrated", "SCS 0.2S（由 CN 推导，未经率定）")
        elif as_float(ia) is not None:
            put("ia_mm", as_float(ia), "user_input", "hydro.loss.ia")
        else:
            put("ia_mm", None, "pending", "hydro.loss.ia")

        put("impervious_pct", as_float(loss.get("impervious_pct", 0)),
            "user_input", "hydro.loss.impervious_pct")

        # ---- lag ----------------------------------------------------------
        if transform.get("lag_mode") == "table":
            lag = as_float((transform.get("lag_table") or {}).get(bridge_id))
            put("lag_min", lag, "user_input" if lag is not None else "pending",
                "hydro.transform.lag_table")
        else:
            factor = as_float(transform.get("lag_factor", 0.6)) or 0.6
            tc = _time_of_concentration(bridge_id, transform, geom, config)
            put("lag_min", round(tc * factor, 3), "derived_uncalibrated",
                f"Tc={tc:.3f} min（{transform.get('tc_method')}，未经率定）")
            detail["tc_min"] = {"value": round(tc, 3), "source": "derived_uncalibrated",
                                "origin": f"hydro.transform.tc_method={transform.get('tc_method')}"}

        put("prf", as_float(transform.get("prf")),
            "user_input" if transform.get("prf") is not None else "pending",
            "hydro.transform.prf")

        method = str(baseflow.get("method") or "none")
        put("baseflow", method, "user_input", "hydro.baseflow.method")

        sources = [item.get("source") for item in detail.values()
                   if item.get("source") in _SOURCE_RANK]
        values["parameter_source"] = _worst_source(sources)

        complete = all(as_float(values.get(field)) is not None
                       for field in ("area_hms_input_km2", "cn", "lag_min", "prf"))
        bridge_review = str(bridge.get("review_status") or "pending")
        if bridge_review == "needs_fix":
            values["review_status"] = "needs_fix"
        elif bridge_review == "checked" and complete:
            values["review_status"] = "checked"
        else:
            values["review_status"] = "pending"
        return values, detail

    def verify(self, ctx):
        checks = []
        path = ctx.path("parameters.csv")
        if not path.is_file():
            return [Check("parameters_written", "fail", "parameters.csv 缺失")]
        rows = read_csv_rows(path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            header = stream.readline().strip().split(",")
        checks.append(Check("parameter_columns",
                            "pass" if header == list(PARAMETER_FIELDS) else "fail",
                            f"列：{header}"))
        errors = validate_parameters(rows, require_hms_inputs=True)
        checks.append(Check("parameter_contract",
                            "pass" if not errors else "fail",
                            "；".join(errors[:6]) if errors else
                            f"{len(rows)} 行满足 PARAMETER_FIELDS 与 HMS 输入要求"))

        sources = load_json_safe(ctx.path("parameter_sources.json"))
        detail = (sources or {}).get("sources") or {}
        missing = [str(row.get("bridge_id")) for row in rows
                   if not detail.get(str(row.get("bridge_id")))]
        if sources is None:
            checks.append(Check("parameter_sources_recorded", "fail",
                                "parameter_sources.json 缺失或无法解析"))
        else:
            checks.append(Check("parameter_sources_recorded",
                                "pass" if not missing else "fail",
                                "每桥每参数都有来源" if not missing else
                                "缺少来源记录：" + "、".join(missing)))

        adopted = (ctx.config.get("hydro") or {}).get("adopted_area_km2") or {}
        overridden = []
        for row in rows:
            bridge_id = str(row.get("bridge_id"))
            user_area = (adopted.get(bridge_id) if isinstance(adopted, dict)
                         else adopted)
            if as_float(user_area) is None:
                continue
            if not math.isclose(as_float(row.get("area_hms_input_km2")) or 0.0,
                                float(user_area), rel_tol=1e-9):
                overridden.append(bridge_id)
        checks.append(Check("gis_does_not_override_adopted",
                            "pass" if not overridden else "fail",
                            "GIS 几何未覆盖采用参数" if not overridden else
                            "被覆盖的桥位：" + "、".join(overridden)))

        derived = [str(row.get("bridge_id")) for row in rows
                   if str(row.get("parameter_source")) == "derived_uncalibrated"]
        mislabelled = [str(row.get("bridge_id")) for row in rows
                       if str(row.get("parameter_source")) != "derived_uncalibrated"
                       and "Tc=" in str((detail.get(str(row.get("bridge_id"))) or {})
                                        .get("lag_min", {}).get("origin", ""))]
        checks.append(Check("derived_values_labelled",
                            "pass" if not mislabelled else "fail",
                            f"{len(derived)} 行为公式推导值（derived_uncalibrated）"))

        pending = [str(row.get("bridge_id")) for row in rows
                   if str(row.get("review_status")) != "checked"]
        if pending:
            checks.append(Check("adopted_parameters_reviewed", "needs_review",
                                "等待人工核定的桥位：" + "、".join(pending)))
        else:
            checks.append(Check("adopted_parameters_reviewed", "pass",
                                f"{len(rows)} 个 active 桥位均已核定"))
        return checks


def load_json_safe(path):
    """Read a JSON artefact; ``None`` when it is missing or cannot be parsed.

    ``contracts.load_json`` raises :class:`ContractError` for both cases, so the
    caller decides what a missing artefact means instead of crashing here.
    """
    try:
        return load_json(path)
    except ContractError:
        return None


# --------------------------------------------------------------------- S07


class S07RainfallStage(Stage):
    """Turn the design storms into rainfall series and one HEC-DSS file each.

    The increments are stamped at the end of their interval, the record is
    written with the HMS Jython runtime and read back before the stage
    accepts it.
    """

    name = "S07_rainfall"
    runtime = "backend+hms-jython"
    depends_on = ()
    outputs = ("scenarios.csv", "rain_summary.json")

    def plan(self, ctx):
        hydro = ctx.config.get("hydro") or {}
        return {"rainfall": hydro.get("rainfall"), "control": hydro.get("control")}

    def run(self, ctx):
        hydro = ctx.config.get("hydro") or {}
        rainfall = hydro.get("rainfall") or {}
        control = hydro.get("control") or {}
        start = datetime.fromisoformat(str(control.get("start")))
        duration_h = as_float(control.get("duration_h"))
        dt_compute = as_int(control.get("dt_min"))
        dt_rain = as_int(rainfall.get("dt_min"))
        window_min = int(round(duration_h * 60))
        if window_min % dt_rain:
            raise ContractError("计算窗口必须能被雨量步长整除")

        rows, summary = [], {}
        policy = rainfall.get("rain_policy")
        formula_factor = None
        if rainfall.get("mode") == "formula":
            formula_factor = float((rainfall.get("formula") or {}).get("factor", 1.0) or 1.0)
        factor_applied = 1 if (policy == "formula_full_precision"
                               and formula_factor is not None
                               and not math.isclose(formula_factor, 1.0)) else 0

        for period, duration, total, base_depth, factor, full_depth in \
                _rainfall_matrix(rainfall):
            names = _scenario_names(period, duration, window_min, dt_compute)
            scenario_id = names["scenario_id"]
            increments = uniform_increments(total, duration, dt_rain, window_min)
            if not math.isclose(sum(increments), float(total), rel_tol=1e-12,
                                abs_tol=1e-9):
                raise ContractError(f"{scenario_id} 的增量雨量之和与总雨量不一致")
            stamps = interval_end_times(start.isoformat(), dt_rain, len(increments))

            csv_path = ctx.path(f"rain_{scenario_id}.csv")
            write_csv_rows(csv_path,
                           [{"datetime_end": stamp, "end_min": (index + 1) * dt_rain,
                             "increment_mm": f"{value:.6f}"}
                            for index, (stamp, value) in enumerate(zip(stamps, increments))],
                           ("datetime_end", "end_min", "increment_mm"))

            block = start.strftime("%d%b%Y").replace(" 0", " ")
            pathname = dss.precipitation_input_pathname(
                names["gage_name"], interval=dt_rain, block=block)
            dss_path = ctx.path(f"rain_{scenario_id}.dss")
            report = self._write_rain(ctx, scenario_id, dss_path, pathname,
                                      increments, start, dt_rain)
            summary[scenario_id] = {
                "scenario_id": scenario_id,
                "T_year": period,
                "D_min": duration,
                "rain_policy": policy,
                "design_factor_applied": factor_applied,
                "base_depth_mm": None if base_depth is None else round(base_depth, 9),
                "increment_factor": factor,
                "formula_depth_mm": None if full_depth is None else round(full_depth, 9),
                "input_total_mm": round(float(total), 9),
                "interval_count": len(increments),
                "wet_interval_count": sum(1 for value in increments if value > 0),
                "increment_coefficient_mm": round(float(total) / max(
                    1, sum(1 for value in increments if value > 0)), 9),
                "interval_end_stamp": "end_of_interval",
                "pathname": pathname,
                "dss_path": str(dss_path),
                "readback": report,
            }
            rows.append({
                "scenario_id": scenario_id, "T_year": period, "D_min": duration,
                "rain_pattern": rainfall.get("pattern"),
                "rain_total_mm": round(float(total), 9),
                "rain_policy": policy,
                "design_factor_applied": factor_applied,
                "dt_rain_min": dt_rain, "dt_compute_min": dt_compute,
                "start": start.isoformat(),
                "end": (start + timedelta(minutes=window_min)).isoformat(),
                "basin_name": names["basin_name"], "met_name": names["met_name"],
                "control_name": names["control_name"], "gage_name": names["gage_name"],
                "run_name": names["run_name"], "evidence_status": "not_run",
            })

        require_valid(validate_scenarios(rows), "工况表")
        write_csv_rows(ctx.path("scenarios.csv"), rows, SCENARIO_FIELDS)
        dump_json(ctx.path("rain_summary.json"), {
            "schema_version": "1.0",
            "generated": datetime.now().isoformat(timespec="seconds"),
            "rule": "增量雨量按区间末打时标；总雨量、公式值与增量系数只乘一次",
            "scenarios": summary,
        })

    def _write_rain(self, ctx, scenario_id, dss_path, pathname, increments,
                    start, dt_rain):
        values = []
        times = []
        for index, value in enumerate(increments):
            stamp = start + timedelta(minutes=dt_rain * (index + 1))
            times.append(_dss_minutes(stamp))
            values.append(float(value))
        result_path = ctx.path(f"rain_{scenario_id}_dss_result.json")
        launcher.run_script(
            ctx.env, launcher.script_path(ctx.env, "write_rain.py"),
            params={"dss_path": str(dss_path), "pathname": pathname,
                    "values": values, "times": times, "units": "MM",
                    "type": "PER-CUM", "result_path": str(result_path)},
            log_path=ctx.path(f"rain_{scenario_id}_dss.log"))
        report = launcher.read_result(result_path)
        if not report.get("ok"):
            raise ContractError(
                "雨量 DSS 写回校验失败：" + str(report)[:300])
        return report

    def verify(self, ctx):
        """Check the rainfall products against the rules of the manual."""
        checks = []
        scenarios_path = ctx.path("scenarios.csv")
        summary_path = ctx.path("rain_summary.json")
        if not scenarios_path.is_file():
            return [Check("rainfall_outputs", "fail", "scenarios.csv 缺失")]
        if not summary_path.is_file():
            return [Check("rainfall_outputs", "fail", "rain_summary.json 缺失")]

        rows = read_csv_rows(scenarios_path)
        errors = validate_scenarios(rows)
        checks.append(Check("scenario_contract",
                            "pass" if not errors else "fail",
                            "；".join(errors[:6]) if errors else
                            f"{len(rows)} 个工况满足 SCENARIO_FIELDS"))

        summary = load_json_safe(summary_path)
        if summary is None:
            checks.append(Check("rain_summary_readable", "fail",
                                "rain_summary.json 缺失或无法解析"))
            return checks
        scenarios = summary.get("scenarios") or {}

        # --- the increments add up to the design depth --------------------
        bad_sum, bad_stamp, checked = [], [], 0
        for row in rows:
            scenario_id = str(row.get("scenario_id"))
            csv_path = ctx.path(f"rain_{scenario_id}.csv")
            if not csv_path.is_file():
                bad_sum.append(f"{scenario_id}（缺 rain_{scenario_id}.csv）")
                continue
            items = read_csv_rows(csv_path)
            increments = [as_float(item.get("increment_mm")) or 0.0 for item in items]
            total = as_float(row.get("rain_total_mm")) or 0.0
            checked += 1
            if not math.isclose(sum(increments), total, rel_tol=1e-6, abs_tol=1e-9):
                bad_sum.append(f"{scenario_id}（增量之和 {sum(increments)} != "
                               f"rain_total_mm {total}）")
            # the increments are stamped at the end of their interval
            window_start = datetime.fromisoformat(str(row["start"]))
            for item in items:
                end_min = as_int(item.get("end_min"))
                expected = (window_start + timedelta(minutes=end_min)).isoformat()
                if str(item.get("datetime_end")) != expected:
                    bad_stamp.append(f"{scenario_id}（{item.get('datetime_end')} != "
                                     f"{expected}）")
                    break
        checks.append(Check("rain_increments_sum",
                            "pass" if not bad_sum else "fail",
                            f"{checked} 个工况的增量之和等于 rain_total_mm（相对误差 ≤1e-6）"
                            if not bad_sum else "；".join(bad_sum[:6])))
        checks.append(Check("rain_interval_end_stamp",
                            "pass" if not bad_stamp else "fail",
                            "每个增量都按区间末打时标" if not bad_stamp else
                            "；".join(bad_stamp[:6])))

        # --- the design factor is applied exactly once ---------------------
        bad_factor = []
        for row in rows:
            scenario_id = str(row.get("scenario_id"))
            info = scenarios.get(scenario_id) or {}
            factor = as_float(info.get("increment_factor"))
            policy = str(row.get("rain_policy") or "")
            expected = 1 if (policy == "formula_full_precision" and factor is not None
                             and not math.isclose(factor, 1.0)) else 0
            if as_int(row.get("design_factor_applied")) != expected:
                bad_factor.append(f"{scenario_id}（{row.get('design_factor_applied')} "
                                  f"!= {expected}）")
        checks.append(Check("design_factor_applied_once",
                            "pass" if not bad_factor else "fail",
                            "design_factor_applied 与 rain_policy 一致（增量因子只乘一次）"
                            if not bad_factor else "；".join(bad_factor[:6])))

        # --- the four columns of rain_summary.json -------------------------
        bad_columns = []
        for scenario_id, info in scenarios.items():
            for field in ("base_depth_mm", "increment_factor", "formula_depth_mm",
                          "input_total_mm"):
                if field not in info:
                    bad_columns.append(f"{scenario_id} 缺 {field}")
            base = as_float(info.get("base_depth_mm"))
            factor = as_float(info.get("increment_factor"))
            formula = as_float(info.get("formula_depth_mm"))
            total = as_float(info.get("input_total_mm"))
            if base is None or factor is None or formula is None or total is None:
                continue
            if not math.isclose(base * factor, formula, rel_tol=1e-9, abs_tol=1e-9):
                bad_columns.append(f"{scenario_id}（基础 × 因子 != 公式值）")
            if not math.isclose(formula, total, rel_tol=1e-9, abs_tol=1e-9):
                bad_columns.append(f"{scenario_id}（公式值 != 实际输入总雨量）")
        checks.append(Check("rain_summary_columns",
                            "pass" if not bad_columns else "fail",
                            "每个工况都有基础雨量/增量因子/公式雨量/实际输入四列且自洽"
                            if not bad_columns else "；".join(bad_columns[:6])))

        # --- every rainfall record was read back ---------------------------
        bad_dss = []
        for row in rows:
            scenario_id = str(row.get("scenario_id"))
            info = scenarios.get(scenario_id) or {}
            report = info.get("readback") or {}
            if not report:
                bad_dss.append(f"{scenario_id}（无读回记录）")
                continue
            if not report.get("ok"):
                bad_dss.append(f"{scenario_id}（读回校验未通过）")
                continue
            if (str(report.get("type_read")) != "PER-CUM"
                    or str(report.get("units_read")) != "MM"):
                bad_dss.append(f"{scenario_id}（类型/单位 "
                               f"{report.get('type_read')}/{report.get('units_read')}）")
                continue
            if (as_int(report.get("number_values_read"))
                    != as_int(report.get("number_values_written"))):
                bad_dss.append(f"{scenario_id}（读回值数与写入不一致）")
                continue
            if as_int(report.get("interval_minutes")) != as_int(row.get("dt_rain_min")):
                bad_dss.append(f"{scenario_id}（步长 {report.get('interval_minutes')} "
                               f"!= {row.get('dt_rain_min')}）")
                continue
            csv_path = ctx.path(f"rain_{scenario_id}.csv")
            increments = [as_float(item.get("increment_mm")) or 0.0
                          for item in read_csv_rows(csv_path)]
            biggest = max(increments) if increments else 0.0
            difference = as_float(report.get("max_value_difference")) or 0.0
            if difference > 1e-4 * max(1.0, biggest):
                bad_dss.append(f"{scenario_id}（读回值偏差 {difference} mm）")
                continue
            try:
                start = datetime.fromisoformat(str(report.get("start")))
                end = datetime.fromisoformat(str(report.get("end")))
            except (TypeError, ValueError):
                bad_dss.append(f"{scenario_id}（读回时间窗无法解析）")
                continue
            # the record starts at the end of the first interval and ends at
            # the end of the computation window
            expected_start = (datetime.fromisoformat(str(row["start"]))
                              + timedelta(minutes=as_int(row.get("dt_rain_min"))))
            expected_end = datetime.fromisoformat(str(row["end"]))
            if start != expected_start or end != expected_end:
                bad_dss.append(f"{scenario_id}（时间窗 {start}..{end} != "
                               f"{expected_start}..{expected_end}）")
        checks.append(Check("rain_dss_readback",
                            "pass" if not bad_dss else "fail",
                            "每个工况的雨量 DSS 记录存在，类型/单位/时间窗/步长正确，"
                            "值与 CSV 一致" if not bad_dss else
                            "；".join(bad_dss[:6])))

        # --- the window is divisible by both time steps --------------------
        bad_window = []
        for row in rows:
            start = datetime.fromisoformat(str(row["start"]))
            end = datetime.fromisoformat(str(row["end"]))
            window = int((end - start).total_seconds() // 60)
            for field in ("dt_rain_min", "dt_compute_min"):
                step = as_int(row.get(field))
                if not step or window % step:
                    bad_window.append(f"{row.get('scenario_id')}（{window} min "
                                      f"不能被 {field}={step} 整除）")
        checks.append(Check("rain_window_divisible",
                            "pass" if not bad_window else "fail",
                            "每个工况的计算窗口都能被雨量步长与计算步长整除"
                            if not bad_window else "；".join(bad_window[:6])))
        return checks


# --------------------------------------------------------------------- S08


class S08HmsProjectStage(Stage):
    """Write one HEC-HMS project per scenario and compare it with the table.

    The generated component files are parsed back and compared field by
    field with ``parameters.csv``; the differences are written to
    ``hms_parameter_diff.csv``.
    """

    name = "S08_hms_project"
    runtime = "backend"
    depends_on = ("S06_parameters", "S07_rainfall")
    outputs = ("hms_parameter_diff.csv", "project_manifest.json")

    def input_files(self, ctx):
        out = []
        for stage, name in (("S06_parameters", "parameters.csv"),
                            ("S07_rainfall", "scenarios.csv")):
            path = ctx.upstream(stage, name)
            if path.is_file():
                out.append(path)
        return out

    def plan(self, ctx):
        return {"scenarios": len(ctx.upstream_csv("S07_rainfall", "scenarios.csv"))}

    def run(self, ctx):
        parameters = read_csv_rows(ctx.upstream("S06_parameters", "parameters.csv"))
        scenarios = read_csv_rows(ctx.upstream("S07_rainfall", "scenarios.csv"))
        diffs, manifest = [], {"schema_version": "1.0", "projects": []}

        for scenario in scenarios:
            scenario_id = str(scenario["scenario_id"])
            project_dir = ctx.path(scenario_id)
            project_dir.mkdir(parents=True, exist_ok=True)
            project_name = "famidas"
            # the rainfall record belongs to S07; the gage of the generated
            # project has to point at that file, not at a copy in this stage
            gage_dss = ctx.upstream("S07_rainfall", f"rain_{scenario_id}.dss")
            if not gage_dss.is_file():
                raise ContractError(
                    f"上游 S07 没有写出雨量 DSS：{gage_dss}")
            control_name = str(scenario["control_name"])

            subbasins = []
            for row in parameters:
                name = str(row.get("hms_name"))
                cn = as_float(row.get("cn"))
                ia_mm = as_float(row.get("ia_mm"))
                if cn is None:
                    raise ContractError(f"桥位 {row.get('bridge_id')} 没有采用 CN")
                if ia_mm is None:
                    raise ContractError(f"桥位 {row.get('bridge_id')} 没有采用 Ia")
                # HEC-HMS 4.14 writes the curve number method as
                # "LossRate: SCS" (its run log calls it "SCS Curve Number
                # loss method"); the adopted CN and Ia are the parameter keys
                # of that method.
                subbasins.append({
                    "name": name,
                    "area_km2": as_float(row.get("area_hms_input_km2")),
                    "curve_number": cn,
                    "initial_abstraction": round(ia_mm, 6),
                    "lag_min": as_float(row.get("lag_min")),
                    "impervious_pct": as_float(row.get("impervious_pct")) or 0,
                })

            start = datetime.fromisoformat(str(scenario["start"]))
            end = datetime.fromisoformat(str(scenario["end"]))
            dt_compute = as_int(scenario.get("dt_compute_min"))
            dt_rain = as_int(scenario.get("dt_rain_min"))
            gage_pathname = dss.precipitation_input_pathname(
                str(scenario["gage_name"]), interval=dt_rain,
                block=start.strftime("%d%b%Y").replace(" 0", " "))

            files = {
                f"{project_name}.hms": pw.hms_project_file(
                    project_name, description=f"FAMIDAS {scenario_id}",
                    basin_name=str(scenario["basin_name"]),
                    basin_file=f"{project_name}.basin",
                    met_name=str(scenario["met_name"]),
                    met_file=f"{project_name}.met",
                    control_name=control_name,
                    control_file=f"{project_name}.control",
                    dss_file=f"{project_name}.dss"),
                f"{project_name}.basin": pw.basin_file(
                    str(scenario["basin_name"]), subbasins,
                    description=f"FAMIDAS {scenario_id}"),
                f"{project_name}.met": pw.met_file(
                    str(scenario["met_name"]), str(scenario["basin_name"]),
                    str(scenario["gage_name"]),
                    subbasins=[item["name"] for item in subbasins],
                    description=f"FAMIDAS {scenario_id}"),
                f"{project_name}.control": pw.control_file(
                    control_name, start, end, dt_compute,
                    description=f"FAMIDAS {scenario_id}"),
                f"{project_name}.gage": pw.gage_file(project_name, [{
                    "name": str(scenario["gage_name"]),
                    "dss_path": str(gage_dss),
                    "pathname": gage_pathname.replace(
                        dss.parse_pathname(gage_pathname)["D"], ""),
                    "start": start, "end": end}],
                    description=f"FAMIDAS {scenario_id}"),
                f"{project_name}.run": pw.run_file(
                    str(scenario["run_name"]), str(scenario["basin_name"]),
                    str(scenario["met_name"]), control_name,
                    log_file=f"{scenario['run_name']}.log",
                    dss_file=f"{scenario['run_name']}.dss",
                    description=f"FAMIDAS {scenario_id}"),
            }
            for name, text in files.items():
                (project_dir / name).write_text(text, encoding="utf-8")

            diffs.extend(self._compare(scenario_id, files, parameters))
            manifest["projects"].append({
                "scenario_id": scenario_id,
                "project_dir": str(project_dir),
                "project_file": str(project_dir / f"{project_name}.hms"),
                "project_name": project_name,
                "basin_name": str(scenario["basin_name"]),
                "met_name": str(scenario["met_name"]),
                "control_name": control_name,
                "gage_name": str(scenario["gage_name"]),
                "run_name": str(scenario["run_name"]),
                "elements": [item["name"] for item in subbasins],
                "external_dss": [{"role": "rainfall", "path": str(gage_dss),
                                  "pathname": gage_pathname}],
                "output_dss": str(project_dir / f"{scenario['run_name']}.dss"),
                "files": sorted(files),
            })

        write_csv_rows(ctx.path("hms_parameter_diff.csv"), diffs,
                       ("scenario_id", "bridge_id", "field", "parameter_value",
                        "file_value", "source_file", "status"))
        dump_json(ctx.path("project_manifest.json"), manifest)

    def _compare(self, scenario_id, files, parameters):
        """Compare the generated files with the adopted parameter table."""
        diffs = []
        basin = pw.parse_basin(files["famidas.basin"])
        met = pw.parse_met(files["famidas.met"])
        gages = pw.parse_gages(files["famidas.gage"])
        runs = pw.parse_runs(files["famidas.run"])
        project = pw.parse_project(files["famidas.hms"])
        by_name = {str(row.get("hms_name")): row for row in parameters}

        def compare(field, expected, actual, source, tol=1e-9):
            status = "match"
            if expected is None or expected == "":
                status = "match" if actual in ("", None) else "mismatch"
            else:
                try:
                    if not math.isclose(float(expected), float(actual), rel_tol=tol):
                        status = "mismatch"
                except (TypeError, ValueError):
                    status = "match" if str(expected) == str(actual) else "mismatch"
            diffs.append({"scenario_id": scenario_id, "bridge_id": "",
                          "field": field, "parameter_value": expected,
                          "file_value": actual, "source_file": source,
                          "status": status})

        for name, row in by_name.items():
            sub = basin["subbasins"].get(name)
            if sub is None:
                diffs.append({"scenario_id": scenario_id, "bridge_id": row.get("bridge_id"),
                              "field": "subbasin", "parameter_value": name,
                              "file_value": "", "source_file": "famidas.basin",
                              "status": "mismatch"})
                continue
            compare(f"{name}.area_km2", row.get("area_hms_input_km2"),
                    sub.get("area_km2"), "famidas.basin")
            # the adopted curve number and initial abstraction are the
            # parameter keys of the "LossRate: SCS" loss method
            compare(f"{name}.curve_number", row.get("cn"),
                    sub.get("curve_number"), "famidas.basin", tol=1e-6)
            compare(f"{name}.initial_abstraction", row.get("ia_mm"),
                    sub.get("initial_abstraction"), "famidas.basin", tol=1e-6)
            compare(f"{name}.lag_min", row.get("lag_min"), sub.get("lag_min"),
                    "famidas.basin")
            compare(f"{name}.loss_method", "SCS",
                    sub.get("loss_method"), "famidas.basin")
            compare(f"{name}.transform", "SCS", sub.get("transform"), "famidas.basin")
            compare(f"{name}.baseflow", "None", sub.get("baseflow"), "famidas.basin")
            # HEC-HMS 4.14 has no key for the peak discharge factor of the SCS
            # unit hydrograph; the value is adopted but cannot be applied
            diffs.append({"scenario_id": scenario_id, "bridge_id": row.get("bridge_id"),
                          "field": f"{name}.prf", "parameter_value": row.get("prf"),
                          "file_value": "", "source_file": "famidas.basin",
                          "status": "not_applicable"})
            compare(f"{name}.gage", row.get("hms_name") and
                    met["gages"].get(name, ""), met["gages"].get(name, ""),
                    "famidas.met")
            diffs.append({"scenario_id": scenario_id, "bridge_id": row.get("bridge_id"),
                          "field": f"{name}.gage", "parameter_value":
                          met["gages"].get(name, ""), "file_value":
                          met["gages"].get(name, ""), "source_file": "famidas.met",
                          "status": "match" if met["gages"].get(name) else "mismatch"})
        return diffs

    def verify(self, ctx):
        checks = []
        path = ctx.path("hms_parameter_diff.csv")
        if not path.is_file():
            return [Check("hms_diff_written", "fail", "hms_parameter_diff.csv 缺失")]
        rows = read_csv_rows(path)
        bad = [row for row in rows if row.get("status") == "mismatch"]
        checks.append(Check("hms_files_match_parameters",
                            "pass" if not bad else "fail",
                            f"{len(rows)} 个字段比对，全部一致" if not bad else
                            "不一致：" + "；".join(f"{r.get('field')}={r.get('file_value')}"
                                             for r in bad[:6])))
        # the parameters that HEC-HMS 4.14 cannot express are reported, not
        # silently dropped
        unsupported = sorted({row.get("field") for row in rows
                              if row.get("status") == "not_applicable"})
        checks.append(Check("hms_unsupported_parameters",
                            "pass" if not unsupported else "warn",
                            "没有无法表达的参数" if not unsupported else
                            "HEC-HMS 4.14 无法表达：" + "、".join(unsupported)))
        manifest = load_json_safe(ctx.path("project_manifest.json"))
        projects = (manifest or {}).get("projects") or []
        if manifest is None:
            checks.append(Check("hms_projects_generated", "fail",
                                "project_manifest.json 缺失或无法解析"))
        else:
            checks.append(Check("hms_projects_generated",
                                "pass" if projects else "fail",
                                f"{len(projects)} 个工况工程"))
        names = set()
        duplicate = []
        for project in projects:
            # every scenario is its own HEC-HMS project, so the same element
            # names are expected in different projects; they only have to be
            # unique inside one project
            local = set()
            for element in project.get("elements") or []:
                if element in local:
                    duplicate.append(f"{project.get('scenario_id')}/{element}")
                local.add(element)
                names.add(element)
        checks.append(Check("element_names_unique",
                            "pass" if not duplicate else "fail",
                            f"{len(names)} 个元素名在各自工况内唯一" if not duplicate
                            else "重复：" + "、".join(duplicate)))
        not_ascii = sorted({element for element in names
                            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", element)})
        checks.append(Check("element_names_ascii",
                            "pass" if not not_ascii else "fail",
                            "元素名都是 ASCII 名称" if not not_ascii else
                            "非法元素名：" + "、".join(not_ascii)))
        # a gage that points at a file that does not exist makes HEC-HMS
        # abort the run with "Errors in gage data"
        missing_dss = []
        for project in projects:
            for item in project.get("external_dss") or []:
                if not Path(str(item.get("path"))).is_file():
                    missing_dss.append(f"{project.get('scenario_id')}/"
                                       f"{item.get('role')}")
        checks.append(Check("external_rainfall_dss_present",
                            "pass" if not missing_dss else "fail",
                            "每个工况引用的外部雨量 DSS 都存在" if not missing_dss
                            else "缺失：" + "、".join(missing_dss[:6])))
        return checks


# --------------------------------------------------------------------- S09


class S09HmsRunStage(Stage):
    """Compute every scenario, one after the other, in its own project."""

    name = "S09_hms_run"
    runtime = "hms-jython"
    depends_on = ("S08_hms_project",)
    outputs = ("run_results.json", "scenarios.csv")

    def input_files(self, ctx):
        out = []
        for stage, name in (("S08_hms_project", "project_manifest.json"),
                            ("S07_rainfall", "scenarios.csv")):
            path = ctx.upstream(stage, name)
            if path.is_file():
                out.append(path)
        return out

    def plan(self, ctx):
        manifest = load_json_safe(ctx.upstream("S08_hms_project",
                                               "project_manifest.json"))
        return {"projects": len((manifest or {}).get("projects") or [])}

    def run(self, ctx):
        manifest = load_json_safe(ctx.upstream("S08_hms_project",
                                               "project_manifest.json"))
        if not manifest:
            raise ContractError("上游 S08 的 project_manifest.json 缺失或无法解析")
        projects = manifest.get("projects") or []
        if not projects:
            raise ContractError("上游 S08 没有生成任何工况工程")
        scenarios = {str(row["scenario_id"]): row for row in
                     read_csv_rows(ctx.upstream("S07_rainfall", "scenarios.csv"))}
        results = []
        for project in projects:
            scenario_id = str(project["scenario_id"])
            output_dss = Path(project["output_dss"])
            if output_dss.is_file():
                output_dss.unlink()
            log_path = ctx.path(scenario_id) / "hms_console.log"
            result_path = ctx.path(scenario_id) / "compute_result.json"
            outcome = launcher.run_script(
                ctx.env, launcher.script_path(ctx.env, "compute.py"),
                params={"project_path": project["project_file"],
                        "run_name": project["run_name"],
                        "result_path": str(result_path)},
                log_path=log_path)
            record = {
                "scenario_id": scenario_id,
                "run_name": project["run_name"],
                "project_file": project["project_file"],
                "output_dss": str(output_dss),
                "console_log": str(log_path),
                "exit_code": outcome["exit_code"],
                "started": outcome["started"],
                "ended": outcome["ended"],
                "seconds": outcome["seconds"],
                "output_dss_exists": output_dss.is_file(),
                "output_dss_bytes": output_dss.stat().st_size if output_dss.is_file() else 0,
            }
            if result_path.is_file():
                record["hms"] = launcher.read_result(result_path)
            record["log_failures"] = launcher.log_has_failure(outcome["console"])
            record["dss_records"] = self._verify_output(ctx, scenario_id, project,
                                                         scenarios.get(scenario_id, {}),
                                                         output_dss)
            results.append(record)
        dump_json(ctx.path("run_results.json"), {
            "schema_version": "1.0",
            "generated": datetime.now().isoformat(timespec="seconds"),
            "success_rule": ("退出码 0 只是必要条件：还必须在本次的输出 DSS 中查到每个桥位的 "
                              "FLOW 记录（条数、pathname、时窗）"),
            "runs": results,
        })
        # the scenario table of S07 still says "not_run": only this stage
        # knows whether HEC-HMS really computed the scenario
        self._publish_evidence(ctx, results)

    def _publish_evidence(self, ctx, results):
        """Write the scenario table with the evidence status of this run."""
        rows = read_csv_rows(ctx.upstream("S07_rainfall", "scenarios.csv"))
        statuses = {}
        for record in results:
            report = record.get("dss_records") or {}
            elements = report.get("elements") or {}
            ok = bool(elements) and all(item.get("ok") for item in elements.values())
            statuses[str(record.get("scenario_id"))] = "complete" if ok else "failed"
        updated = []
        for row in rows:
            item = dict(row)
            scenario_id = str(item.get("scenario_id"))
            item["evidence_status"] = statuses.get(
                scenario_id, item.get("evidence_status") or "not_run")
            updated.append(item)
        require_valid(validate_scenarios(updated), "工况表")
        write_csv_rows(ctx.path("scenarios.csv"), updated, SCENARIO_FIELDS)

    def _verify_output(self, ctx, scenario_id, project, scenario, output_dss):
        """Check the output DSS content, not only the exit code."""
        report = {"checked": False, "elements": {}, "records": 0}
        if not output_dss.is_file():
            report["error"] = "输出 DSS 不存在"
            return report
        catalog_csv = ctx.path(scenario_id) / "output_catalog.csv"
        launcher.run_script(
            ctx.env, launcher.script_path(ctx.env, "catalog.py"),
            params={"dss_path": str(output_dss), "out_csv": str(catalog_csv),
                    "result_path": str(ctx.path(scenario_id) / "output_catalog.json"),
                    "scenario_id": scenario_id, "details": True},
            log_path=ctx.path(scenario_id) / "output_catalog.log")
        catalogue = read_csv_rows(catalog_csv)
        report["records"] = len(catalogue)
        run = f"RUN:{str(project['run_name']).upper()}"
        interval = dss.normalise_interval(scenario.get("dt_compute_min") or 1)
        start = scenario.get("start")
        end = scenario.get("end")
        expected = 0
        if start and end and scenario.get("dt_compute_min"):
            span = datetime.fromisoformat(str(end)) - datetime.fromisoformat(str(start))
            expected = int(span.total_seconds() // 60 // int(scenario["dt_compute_min"])) + 1
        for element in project.get("elements") or []:
            found = []
            for row in catalogue:
                parts = dss.parse_pathname(row["pathname"])
                if parts["B"] != str(element).upper() or parts["C"] != "FLOW":
                    continue
                if parts["F"] != run:
                    continue
                if dss.normalise_interval(parts["E"]) != interval:
                    continue
                found.append(row)
            detail = {"count": len(found), "pathnames": [row["pathname"] for row in found],
                      "types": sorted({row["type"] for row in found}),
                      "units": sorted({row["units"] for row in found})}
            starts = [row.get("start") for row in found if row.get("start")]
            ends = [row.get("end") for row in found if row.get("end")]
            detail["first"] = min(starts) if starts else ""
            detail["last"] = max(ends) if ends else ""
            detail["expected_values"] = expected
            values = [as_int(row.get("number_values")) for row in found]
            detail["values"] = values
            # a record that is longer than a day is stored in several data
            # block dates; the number of values of the whole logical record is
            # their sum
            total = sum(value for value in values if value)
            detail["value_total"] = total
            window_ok = True
            if start and end:
                window_ok = (detail["first"].startswith(str(start))
                             and detail["last"].startswith(str(end)))
            detail["window_ok"] = window_ok
            detail["ok"] = (bool(found) and detail["units"] == ["M3/S"]
                            and (not expected or total == expected) and window_ok)
            report["elements"][element] = detail
        report["checked"] = True
        return report

    def verify(self, ctx):
        checks = []
        payload = load_json_safe(ctx.path("run_results.json"))
        if payload is None:
            return [Check("run_results_written", "fail",
                          "run_results.json 缺失或无法解析")]
        if not isinstance(payload, dict):
            return [Check("run_results_written", "fail",
                          "run_results.json 不是 JSON 对象")]
        runs = payload.get("runs") or []
        failed = [run for run in runs if run.get("exit_code") != 0]
        checks.append(Check("hms_exit_code",
                            "pass" if not failed else "fail",
                            f"{len(runs)} 个工况退出码均为 0" if not failed else
                            "失败：" + "、".join(f"{r.get('scenario_id')}"
                                                f"({r.get('exit_code')})" for r in failed)))
        noisy = [run for run in runs if run.get("log_failures")]
        checks.append(Check("hms_log_clean",
                            "pass" if not noisy else "fail",
                            "控制台日志无失败/缺数据标记" if not noisy else
                            "；".join(noisy[0].get("log_failures")[:3])))
        missing = [run for run in runs if not run.get("output_dss_exists")]
        checks.append(Check("hms_output_dss_created",
                            "pass" if not missing else "fail",
                            "每个工况都有本次生成的输出 DSS" if not missing else
                            "缺失：" + "、".join(r.get("scenario_id") for r in missing)))
        not_computed = [run for run in runs if not (run.get("hms") or {}).get("ok")]
        checks.append(Check("hms_compute_ok",
                            "pass" if not not_computed else "fail",
                            "每个工况 computeRun 正常返回" if not not_computed else
                            "未完成：" + "、".join(r.get("scenario_id")
                                                for r in not_computed)))
        # the exit code alone proves nothing: the output DSS of this run has to
        # hold a FLOW record for every bridge of the scenario
        empty = [run for run in runs
                 if not (run.get("dss_records") or {}).get("records")]
        total = sum((run.get("dss_records") or {}).get("records") or 0
                    for run in runs)
        checks.append(Check("hms_output_dss_has_records",
                            "pass" if not empty else "fail",
                            f"{len(runs)} 个工况共 {total} 条输出记录" if not empty
                            else "输出 DSS 没有记录：" + "、".join(
                                str(run.get("scenario_id")) for run in empty)))
        incomplete = []
        for run in runs:
            report = run.get("dss_records") or {}
            if not report.get("checked"):
                incomplete.append(f"{run.get('scenario_id')}（未核对）")
                continue
            for element, detail in (report.get("elements") or {}).items():
                if not detail.get("ok"):
                    incomplete.append(f"{run.get('scenario_id')}/{element}"
                                      f"（{detail.get('count')} 条，"
                                      f"间隔 {detail.get('expected_values')}）")
        checks.append(Check("hms_flow_records_complete",
                            "pass" if not incomplete else "fail",
                            "每个工况每个桥位都有时窗与间隔正确的 FLOW 记录"
                            if not incomplete else "；".join(incomplete[:6])))
        return checks


# --------------------------------------------------------------------- S10


class S10DssExtractStage(Stage):
    """Read the computed flow series out of the HEC-DSS output files."""

    name = "S10_dss_extract"
    runtime = "hms-jython"
    depends_on = ("S09_hms_run",)
    outputs = ("dss_catalog.csv", "series.csv", "series_metadata.json",
               "scenarios.csv")

    def input_files(self, ctx):
        out = []
        for stage, name in (("S08_hms_project", "project_manifest.json"),
                            ("S09_hms_run", "run_results.json"),
                            ("S06_parameters", "parameters.csv"),
                            ("S07_rainfall", "scenarios.csv")):
            path = ctx.upstream(stage, name)
            if path.is_file():
                out.append(path)
        return out

    def plan(self, ctx):
        manifest = load_json_safe(ctx.upstream("S08_hms_project",
                                               "project_manifest.json"))
        return {"projects": len((manifest or {}).get("projects") or [])}

    def run(self, ctx):
        manifest = load_json_safe(ctx.upstream("S08_hms_project",
                                               "project_manifest.json"))
        if not manifest:
            raise ContractError("上游 S08 的 project_manifest.json 缺失或无法解析")
        projects = manifest.get("projects") or []
        if not projects:
            raise ContractError("上游 S08 没有生成任何工况工程")
        scenarios = {str(row["scenario_id"]): row for row in
                     read_csv_rows(ctx.upstream("S07_rainfall", "scenarios.csv"))}
        # the series table is joined with the parameter table by bridge_id, not
        # by the HEC-HMS element name
        parameters = read_csv_rows(ctx.upstream("S06_parameters", "parameters.csv"))
        bridge_of = {str(row.get("hms_name")): str(row.get("bridge_id"))
                     for row in parameters}
        catalog_rows, series_rows, metadata = [], [], {}

        for project in projects:
            scenario_id = str(project["scenario_id"])
            scenario = scenarios.get(scenario_id, {})
            dss_path = project["output_dss"]
            catalog_csv = ctx.path(scenario_id) / "dss_catalog.csv"
            launcher.run_script(
                ctx.env, launcher.script_path(ctx.env, "catalog.py"),
                params={"dss_path": dss_path, "out_csv": str(catalog_csv),
                        "result_path": str(ctx.path(scenario_id) / "catalog_result.json"),
                        "scenario_id": scenario_id, "details": True},
                log_path=ctx.path(scenario_id) / "catalog.log")
            catalog_entries = read_csv_rows(catalog_csv)
            for row in catalog_entries:
                catalog_rows.append({"scenario_id": scenario_id,
                                     "dss_file": dss_path, **row})
            metadata[scenario_id] = {"dss_file": dss_path, "elements": {}}

            for element in project.get("elements") or []:
                bridge_id = bridge_of.get(element, element)
                flow_pathnames = self._flow_pathnames(catalog_entries, element,
                                                      project["run_name"],
                                                      scenario.get("dt_compute_min"))
                # the loss and the excess of HEC-HMS are the only independent
                # observation of the water balance; they are published next to
                # the flow rows and told apart by their pathname
                aux_pathnames = self._aux_pathnames(catalog_entries, element,
                                                    project["run_name"],
                                                    scenario.get("dt_compute_min"))
                raw_name = f"series_{bridge_id}_raw.csv"
                raw_path = ctx.path(scenario_id) / raw_name
                result_path = ctx.path(scenario_id) / f"extract_{bridge_id}.json"
                launcher.run_script(
                    ctx.env, launcher.script_path(ctx.env, "extract.py"),
                    params={"dss_path": dss_path,
                            "pathnames": flow_pathnames + aux_pathnames,
                            "out_csv": str(raw_path),
                            "result_path": str(result_path),
                            "scenario_id": scenario_id, "bridge_id": bridge_id},
                    log_path=ctx.path(scenario_id) / f"extract_{bridge_id}.log")
                report = launcher.read_result(result_path)
                digest = sha256_file(dss_path)
                for row in read_csv_rows(raw_path):
                    elapsed = self._elapsed(row.get("hec_time"), scenario)
                    series_rows.append({
                        "run_id": ctx.layout.run_id,
                        "scenario_id": scenario_id,
                        "bridge_id": bridge_id,
                        "datetime": row.get("hec_time"),
                        "elapsed_min": elapsed,
                        "Q_m3s": row.get("value"),
                        "units": row.get("units"),
                        "data_type": row.get("type"),
                        "source_file_sha256": digest["sha256"],
                        "pathname": row.get("pathname"),
                    })
                metadata[scenario_id]["elements"][bridge_id] = {
                    "hms_name": element,
                    "raw_csv": str(raw_path),
                    "series": report.get("series"),
                    "flow_pathnames": flow_pathnames,
                    "loss_excess_pathnames": aux_pathnames,
                    "source_file_sha256": digest["sha256"],
                }

        write_csv_rows(ctx.path("dss_catalog.csv"), catalog_rows,
                       ("scenario_id", "dss_file", "pathname", "type", "units",
                        "start", "end", "number_values", "interval_minutes"))
        require_valid(validate_series(series_rows), "时序表")
        write_csv_rows(ctx.path("series.csv"), series_rows, SERIES_FIELDS)
        dump_json(ctx.path("series_metadata.json"), {
            "schema_version": "1.0",
            "generated": datetime.now().isoformat(timespec="seconds"),
            "hec_time_format": "ISO-8601",
            "scenarios": metadata,
        })
        self._publish_evidence(ctx, metadata)

    def _publish_evidence(self, ctx, metadata):
        """Write the scenario table with the evidence status of this run.

        S07 writes the table with ``evidence_status = not_run``, because
        nothing has been computed yet.  Only this stage knows which scenarios
        really carry a flow series, so the final table is published here; the
        report side has to read it from this stage (or from S09).
        """
        rows = read_csv_rows(ctx.upstream("S07_rainfall", "scenarios.csv"))
        updated = []
        for row in rows:
            item = dict(row)
            scenario_id = str(item.get("scenario_id"))
            info = metadata.get(scenario_id) or {}
            elements = info.get("elements") or {}
            ok = bool(elements) and all(detail.get("series")
                                         for detail in elements.values())
            if ok:
                item["evidence_status"] = "complete"
            elif scenario_id in metadata:
                item["evidence_status"] = "failed"
            updated.append(item)
        require_valid(validate_scenarios(updated), "工况表")
        write_csv_rows(ctx.path("scenarios.csv"), updated, SCENARIO_FIELDS)

    def _flow_pathnames(self, catalogue, element, run_name, dt_compute):
        """Every FLOW record of one element, INST-VAL and PER-AVER kept apart."""
        wanted = str(element).upper()
        run = f"RUN:{str(run_name).upper()}"
        interval = dss.normalise_interval(dt_compute or 1)
        found = []
        for row in catalogue:
            pathname = row.get("pathname")
            parts = dss.parse_pathname(pathname)
            if parts["B"] != wanted or parts["C"] != "FLOW" or parts["F"] != run:
                continue
            if dss.normalise_interval(parts["E"]) != interval:
                continue
            found.append(row)
        if not found:
            raise ContractError(f"输出 DSS 中没有 {wanted} 的 FLOW 记录（run {run_name}）")
        # a record longer than a day is stored in several data block dates;
        # they have to be read in chronological order, and the block dates
        # ("31Dec1999", "01Jan2000") do not sort as text
        found.sort(key=lambda row: (str(row.get("start") or ""),
                                    str(row.get("pathname") or "")))
        return [row["pathname"] for row in found]

    def _aux_pathnames(self, catalogue, element, run_name, dt_compute):
        """The loss and the excess records of one element.

        Only the ``PER-CUM`` records in millimetres are used: they carry the
        depth of every interval, so their sum is the total loss and the total
        excess.  The ``INST-CUM`` records (``PRECIP-LOSS-CUM``,
        ``PRECIP-EXCESS-CUM``) hold the running total and must not be summed.
        """
        wanted = str(element).upper()
        run = f"RUN:{str(run_name).upper()}"
        interval = dss.normalise_interval(dt_compute or 1)
        found = []
        for row in catalogue:
            parts = dss.parse_pathname(row.get("pathname"))
            if parts["B"] != wanted or parts["F"] != run:
                continue
            if parts["C"] not in ("PRECIP-EXCESS", "PRECIP-LOSS"):
                continue
            if dss.normalise_interval(parts["E"]) != interval:
                continue
            if str(row.get("type") or "").upper() != "PER-CUM":
                continue
            if str(row.get("units") or "").upper() != "MM":
                continue
            found.append(row)
        if not found:
            # no loss/excess record at all: the water balance then has no
            # independent observation, which the verify step reports
            return []
        # a record longer than a day is stored in several data block dates;
        # they have to be read in chronological order
        found.sort(key=lambda row: (str(row.get("start") or ""),
                                    str(row.get("pathname") or "")))
        return [row["pathname"] for row in found]

    def _elapsed(self, stamp, scenario):
        if not stamp or not scenario.get("start"):
            return ""
        start = datetime.fromisoformat(str(scenario["start"]))
        moment = datetime.fromisoformat(str(stamp))
        return int((moment - start).total_seconds() // 60)

    def verify(self, ctx):
        checks = []
        for name in ("dss_catalog.csv", "series.csv", "series_metadata.json"):
            if not ctx.path(name).is_file():
                return [Check("extract_outputs", "fail", f"{name} 缺失")]
        rows = read_csv_rows(ctx.path("series.csv"))
        checks.append(Check("series_contract",
                            "pass" if not validate_series(rows) else "fail",
                            f"{len(rows)} 行时序满足 SERIES_FIELDS"))
        # the loss and the excess rows of HEC-HMS are told apart from the flow
        # rows by their pathname, type and unit
        flow_rows = [row for row in rows if not is_auxiliary_series_row(row)]
        aux_rows = [row for row in rows if is_auxiliary_series_row(row)]
        units = {str(row.get("units", "")).upper() for row in flow_rows}
        checks.append(Check("series_units_m3s",
                            "pass" if units and units <= {"M3/S", "M3/SEC"} else "fail",
                            "流量单位：" + "、".join(sorted(units))))
        types = {str(row.get("data_type", "")).upper() for row in flow_rows}
        checks.append(Check("series_data_types",
                            "pass" if types <= {"INST-VAL", "PER-AVER"} else "fail",
                            "流量数据类型：" + "、".join(sorted(types))))
        # the loss and the excess of HEC-HMS are the only independent
        # observation of the water balance; without them P = Loss + Pe would
        # only be an algebraic identity
        kinds = {}
        for row in aux_rows:
            key = (str(row.get("scenario_id")), str(row.get("bridge_id")))
            kind = ("loss" if "PRECIP-LOSS" in str(row.get("pathname") or "").upper()
                    else "excess")
            kinds.setdefault(key, set()).add(kind)
        metadata_rows = load_json_safe(ctx.path("series_metadata.json")) or {}
        missing = []
        for scenario_id, info in (metadata_rows.get("scenarios") or {}).items():
            for bridge_id in (info.get("elements") or {}):
                found = kinds.get((scenario_id, bridge_id)) or set()
                if found != {"loss", "excess"}:
                    missing.append(f"{scenario_id}/{bridge_id}"
                                   f"（{'、'.join(sorted(found)) or '无'}）")
        checks.append(Check("series_loss_excess_published",
                            "pass" if not missing else "warn",
                            f"{len(aux_rows)} 行损失/产雨记录，"
                            f"覆盖 {len(kinds)} 个工况/桥位" if not missing else
                            "缺少损失或产雨记录：" + "；".join(missing[:6])))
        metadata = load_json_safe(ctx.path("series_metadata.json"))
        if metadata is None:
            checks.append(Check("every_element_extracted", "fail",
                                "series_metadata.json 缺失或无法解析"))
            return checks
        missing = []
        for scenario_id, info in (metadata.get("scenarios") or {}).items():
            for element, detail in (info.get("elements") or {}).items():
                if not detail.get("series"):
                    missing.append(f"{scenario_id}/{element}")
        checks.append(Check("every_element_extracted",
                            "pass" if not missing else "fail",
                            "每个桥位每个工况都有 FLOW 序列" if not missing else
                            "缺失：" + "、".join(missing[:6])))
        # the published scenario table has to agree with the data that was
        # really extracted
        evidence = read_csv_rows(ctx.path("scenarios.csv"))
        statuses = {str(row.get("scenario_id")): str(row.get("evidence_status"))
                    for row in evidence}
        conflict = []
        for scenario_id, info in (metadata.get("scenarios") or {}).items():
            elements = info.get("elements") or {}
            complete = bool(elements) and all(detail.get("series")
                                               for detail in elements.values())
            expected = "complete" if complete else "failed"
            if statuses.get(scenario_id) != expected:
                conflict.append(f"{scenario_id}（{statuses.get(scenario_id)} != "
                                f"{expected}）")
        checks.append(Check("scenario_evidence_status",
                            "pass" if not conflict else "fail",
                            "有 FLOW 序列的工况标记为 complete" if not conflict else
                            "；".join(conflict[:6])))
        return checks


def stages():
    """The stages of the HEC-HMS side, in pipeline order."""
    return [S06ParametersStage(), S07RainfallStage(), S08HmsProjectStage(),
            S09HmsRunStage(), S10DssExtractStage()]
