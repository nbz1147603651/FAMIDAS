"""Cross-stage and cross-process data contracts for the hydrology module.

Every stage reads and writes only the files described here. A stage that needs
something else is a design error, not an extension point. Validation returns a
list of human-readable problems so that a stage can report all of them at once
instead of failing on the first one.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

SCHEMA_VERSION = "1.0"

EVIDENCE_STATUS = ("complete", "peak_only", "failed", "not_run")
CHECK_STATUS = ("pass", "warn", "fail", "needs_review")
PARAMETER_SOURCE = ("gis_derived", "user_input", "inherited", "derived_uncalibrated", "pending")
REVIEW_STATUS = ("pending", "checked", "needs_fix")
OUTLET_ROLE = ("tributary", "main")
RAIN_MODE = ("formula", "explicit")
RAIN_POLICY = ("formula_full_precision", "archive_actual", "explicit")
CN_MODE = ("uniform", "table", "layers")
LAG_MODE = ("table", "tc_formula")
TC_METHOD = ("kirpich", "bransby_williams", "usbr", "custom")

BRIDGE_FIELDS = ("bridge_id", "hms_name", "x", "y", "crs", "active", "outlet_role",
                 "river", "chainage", "x_snap", "y_snap", "review_status", "reason")
PARAMETER_FIELDS = ("bridge_id", "hms_name", "area_geometry_km2", "area_hms_input_km2",
                    "area_basis", "longest_path_m", "path_status", "z_up_m", "z_out_m",
                    "path_slope_m_m", "basin_slope_pct", "z_min_m", "z_mean_m", "z_max_m",
                    "cn", "ia_mm", "impervious_pct", "lag_min", "prf", "baseflow",
                    "parameter_source", "review_status")
SCENARIO_FIELDS = ("scenario_id", "T_year", "D_min", "rain_pattern", "rain_total_mm",
                   "rain_policy", "design_factor_applied", "dt_rain_min", "dt_compute_min",
                   "start", "end", "basin_name", "met_name", "control_name", "gage_name",
                   "run_name", "evidence_status")
SERIES_FIELDS = ("run_id", "scenario_id", "bridge_id", "datetime", "elapsed_min", "Q_m3s",
                 "units", "data_type", "source_file_sha256", "pathname")
STATISTICS_FIELDS = ("run_id", "scenario_id", "parameter_set_id", "T_year", "D_min",
                     "rain_pattern", "rain_policy", "compute_dt_min", "control_name",
                     "start", "end", "bridge_id", "Qpeak_m3s", "t_peak_min", "V_m3",
                     "rain_mm", "excess_mm", "area_hms_input_km2", "evidence_status",
                     "source_file_sha256")

_ID = r"[A-Za-z0-9_.\-]{1,64}"
_HMS_NAME = r"[A-Za-z][A-Za-z0-9_]{0,63}"


class ContractError(ValueError):
    """Raised when a contract file is missing, unreadable or invalid."""


# --------------------------------------------------------------------------- io


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ContractError(f"缺少文件：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ContractError(f"JSON 无法解析：{path}（{exc}）") from exc


def dump_json(path, obj):
    """Write JSON without NaN/Infinity: those are never valid contract values."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2, default=str)
    target.write_text(text + "\n", encoding="utf-8")
    return target


def read_csv_rows(path):
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            return [dict(row) for row in csv.DictReader(stream)]
    except FileNotFoundError as exc:
        raise ContractError(f"缺少文件：{path}") from exc


def write_csv_rows(path, rows, fields):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fields), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in fields})
    return target


def sha256_file(path, sampled_threshold=512 * 1024 * 1024, chunk=1024 * 1024):
    """Return ``{sha256, bytes, hash_kind}``.

    Files above ``sampled_threshold`` are hashed from size, mtime and three
    1 MiB samples. That keeps stage cache keys cheap for multi-gigabyte rasters;
    the kind is recorded so a reviewer never mistakes it for a full digest.
    """
    target = Path(path)
    size = target.stat().st_size
    digest = hashlib.sha256()
    if size <= sampled_threshold:
        with target.open("rb") as stream:
            for block in iter(lambda: stream.read(chunk), b""):
                digest.update(block)
        return {"sha256": digest.hexdigest(), "bytes": size, "hash_kind": "full"}
    stat = target.stat()
    digest.update(f"{size}:{stat.st_mtime_ns}".encode())
    with target.open("rb") as stream:
        for offset in (0, max(0, size // 2 - chunk // 2), max(0, size - chunk)):
            stream.seek(offset)
            digest.update(stream.read(chunk))
    return {"sha256": digest.hexdigest(), "bytes": size, "hash_kind": "sampled"}


def file_record(path, base=None):
    target = Path(path)
    record = {"path": str(target if base is None else target.relative_to(base)),
              **sha256_file(target)}
    return record


# ----------------------------------------------------------------- small helpers


def is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def as_float(value):
    """Parse a number, returning ``None`` for blank. Rejects NaN and infinities."""
    if is_blank(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def as_int(value):
    if is_blank(value):
        return None
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else None


def _check(cond, message, errors):
    if not cond:
        errors.append(message)
    return cond


def _number(errors, value, label, *, required=True, low=None, high=None, integer=False):
    number = as_int(value) if integer else as_float(value)
    if number is None:
        if required and not is_blank(value):
            errors.append(f"{label} 不是有效数字：{value!r}")
        elif required:
            errors.append(f"{label} 缺失")
        return None
    if low is not None and number < low:
        errors.append(f"{label} 小于 {low}：{number}")
    if high is not None and number > high:
        errors.append(f"{label} 大于 {high}：{number}")
    return number


def _iso_datetime(errors, value, label):
    if is_blank(value):
        errors.append(f"{label} 缺失")
        return None
    try:
        datetime.fromisoformat(str(value))
    except ValueError:
        errors.append(f"{label} 不是 ISO 日期时间：{value!r}")
        return None
    return str(value)


# ------------------------------------------------------------------------ project


def default_project():
    """A minimal valid project. Hydrologic values are placeholders, not defaults."""
    return {
        "schema_version": SCHEMA_VERSION,
        "project_id": "hydro_project",
        "name": "水文分析项目",
        "crs": None,
        "dem_inputs": [],
        "bridges_file": None,
        "bridges": [],
        "hydro": {
            "rainfall": {"mode": "formula", "formula": None, "depths": None,
                         "return_periods": [100], "durations_min": [60],
                         "dt_min": 5, "pattern": "uniform",
                         "rain_policy": "formula_full_precision"},
            "loss": {"method": "SCS_CN", "cn_mode": "uniform", "cn": None,
                     "cn_table": None, "cn_source": "", "ia": "auto_0.2S",
                     "impervious_pct": 0},
            "transform": {"method": "SCS_UH", "lag_mode": "table", "lag_table": None,
                          "tc_method": None, "lag_factor": 0.6, "prf": None},
            "baseflow": {"method": "none"},
            "control": {"start": "2000-01-01T00:00:00", "duration_h": 36, "dt_min": 1},
        },
        "options": {"stream_threshold_km2": 0.02, "working_resolution_m": None,
                    "outlet_snap_max_m": 50, "temp_dir": None},
    }


def validate_project(config):
    """Return the list of problems in a project configuration."""
    errors: list[str] = []
    if not isinstance(config, dict):
        return ["项目配置必须是对象"]
    _check(config.get("schema_version") == SCHEMA_VERSION,
           f"schema_version 必须为 {SCHEMA_VERSION}", errors)
    project_id = config.get("project_id")
    _check(isinstance(project_id, str) and _match(project_id, _ID),
           "project_id 只能包含字母、数字、下划线、点和连字符（1–64 字符）", errors)
    crs = config.get("crs")
    _check(crs is None or (isinstance(crs, str) and crs.strip()),
           "crs 必须是非空字符串或 null（由 DEM 推断）", errors)

    dem = config.get("dem_inputs")
    if _check(isinstance(dem, list) and dem, "dem_inputs 必须是非空数组", errors):
        for item in dem:
            _check(isinstance(item, str) and item.strip(), f"DEM 路径无效：{item!r}", errors)
    _check(bool(config.get("bridges_file")) or bool(config.get("bridges")),
           "必须提供 bridges_file 或内联 bridges", errors)

    hydro = config.get("hydro")
    if not _check(isinstance(hydro, dict), "hydro 缺失", errors):
        return errors

    rain = hydro.get("rainfall") or {}
    _check(rain.get("mode") in RAIN_MODE, f"rainfall.mode 必须是 {RAIN_MODE} 之一", errors)
    _check(rain.get("pattern") == "uniform", "一期仅支持 uniform 雨型", errors)
    _check(rain.get("rain_policy") in RAIN_POLICY,
           f"rainfall.rain_policy 必须是 {RAIN_POLICY} 之一", errors)
    periods = rain.get("return_periods")
    durations = rain.get("durations_min")
    _check(isinstance(periods, list) and periods and all(as_int(p) and as_int(p) > 0 for p in periods),
           "rainfall.return_periods 必须是非空正整数数组", errors)
    _check(isinstance(durations, list) and durations and all(as_int(d) and as_int(d) > 0 for d in durations),
           "rainfall.durations_min 必须是非空正整数数组", errors)
    _number(errors, rain.get("dt_min"), "rainfall.dt_min", low=1, integer=True)
    if rain.get("mode") == "formula":
        formula = rain.get("formula")
        if _check(isinstance(formula, dict), "rainfall.formula 缺失", errors):
            for key in ("a", "b_T", "b_D"):
                _number(errors, formula.get(key), f"rainfall.formula.{key}")
            if formula.get("factor") is not None:
                _number(errors, formula.get("factor"), "rainfall.formula.factor", low=0)
    else:
        depths = rain.get("depths")
        if _check(isinstance(depths, list) and depths,
                  "rainfall.mode=explicit 时必须提供 depths 数组", errors):
            for item in depths:
                if not _check(isinstance(item, dict),
                              "depths 每项必须是对象 {T_year, D_min, rain_total_mm}", errors):
                    continue
                _number(errors, item.get("T_year"), "depths[].T_year", low=1, integer=True)
                _number(errors, item.get("D_min"), "depths[].D_min", low=1, integer=True)
                _number(errors, item.get("rain_total_mm"), "depths[].rain_total_mm", low=0)

    loss = hydro.get("loss") or {}
    _check(loss.get("method") == "SCS_CN", "loss.method 一期仅支持 SCS_CN", errors)
    _check(loss.get("cn_mode") in CN_MODE, f"loss.cn_mode 必须是 {CN_MODE} 之一", errors)
    if loss.get("cn_mode") == "uniform":
        _number(errors, loss.get("cn"), "loss.cn", low=30, high=100)
    _check(loss.get("ia") == "auto_0.2S" or as_float(loss.get("ia")) is not None,
           "loss.ia 必须是 auto_0.2S 或数值（mm）", errors)
    _number(errors, loss.get("impervious_pct", 0), "loss.impervious_pct", low=0, high=100)
    _check(bool(str(loss.get("cn_source", "")).strip()),
           "loss.cn_source 必须写明 CN 的来源（DEM 不能决定 CN）", errors)

    transform = hydro.get("transform") or {}
    _check(transform.get("method") == "SCS_UH", "transform.method 一期仅支持 SCS_UH", errors)
    _check(transform.get("lag_mode") in LAG_MODE, f"transform.lag_mode 必须是 {LAG_MODE} 之一", errors)
    _number(errors, transform.get("prf"), "transform.prf", low=1)
    if transform.get("lag_mode") == "table":
        _check(bool(transform.get("lag_table")),
               "transform.lag_mode=table 时必须提供 lag_table（逐桥分钟数）", errors)
    else:
        _check(transform.get("tc_method") in TC_METHOD,
               f"transform.tc_method 必须是 {TC_METHOD} 之一", errors)
        _number(errors, transform.get("lag_factor", 0.6), "transform.lag_factor", low=0.01, high=2)

    baseflow = hydro.get("baseflow") or {}
    _check(baseflow.get("method") == "none", "baseflow.method 一期仅支持 none", errors)

    control = hydro.get("control") or {}
    _iso_datetime(errors, control.get("start"), "control.start")
    _number(errors, control.get("duration_h"), "control.duration_h", low=0.1)
    _number(errors, control.get("dt_min"), "control.dt_min", low=1, integer=True)

    options = config.get("options") or {}
    _number(errors, options.get("stream_threshold_km2"), "options.stream_threshold_km2", low=1e-6)
    if options.get("working_resolution_m") is not None:
        _number(errors, options.get("working_resolution_m"), "options.working_resolution_m", low=0.01)
    _number(errors, options.get("outlet_snap_max_m"), "options.outlet_snap_max_m", low=0)
    return errors


def _match(text, pattern):
    import re
    return re.fullmatch(pattern, text) is not None


# ------------------------------------------------------------------------ bridges


def normalise_bridges(rows, default_crs=None):
    """Fill derived fields (HMS element name, defaults) without inventing data."""
    out = []
    for row in rows:
        item = {k: row.get(k) for k in BRIDGE_FIELDS}
        bridge_id = str(item.get("bridge_id") or "").strip()
        item["bridge_id"] = bridge_id
        item["hms_name"] = str(item.get("hms_name") or "").strip() or (f"S_{bridge_id}" if bridge_id else "")
        item["crs"] = str(item.get("crs") or "").strip() or (default_crs or "")
        item["active"] = 1 if is_blank(item.get("active")) else item.get("active")
        item["outlet_role"] = str(item.get("outlet_role") or "").strip() or "tributary"
        item["review_status"] = str(item.get("review_status") or "").strip() or "pending"
        for key in ("river", "chainage", "reason"):
            item[key] = "" if item[key] is None else item[key]
        for key in ("x_snap", "y_snap"):
            item[key] = None if is_blank(item[key]) else item[key]
        out.append(item)
    return out


def validate_bridges(rows):
    errors: list[str] = []
    if not rows:
        return ["桥位表为空"]
    seen_ids, seen_names, active = set(), set(), 0
    for index, row in enumerate(rows, 1):
        label = f"桥位 #{index}"
        bridge_id = str(row.get("bridge_id") or "")
        _check(bool(bridge_id) and _match(bridge_id, _ID), f"{label}：bridge_id 无效", errors)
        if bridge_id in seen_ids:
            errors.append(f"{label}：bridge_id 重复 {bridge_id}")
        seen_ids.add(bridge_id)
        name = str(row.get("hms_name") or "")
        _check(_match(name, _HMS_NAME), f"{label}：hms_name 必须是 ASCII 字母开头的名称", errors)
        if name in seen_names:
            errors.append(f"{label}：hms_name 重复 {name}")
        seen_names.add(name)
        _number(errors, row.get("x"), f"{label} x", low=-1e9, high=1e9)
        _number(errors, row.get("y"), f"{label} y", low=-1e9, high=1e9)
        _check(bool(str(row.get("crs") or "").strip()), f"{label}：crs 缺失", errors)
        _check(as_int(row.get("active")) in (0, 1), f"{label}：active 必须是 0 或 1", errors)
        _check(row.get("outlet_role") in OUTLET_ROLE, f"{label}：outlet_role 无效", errors)
        _check(row.get("review_status") in REVIEW_STATUS, f"{label}：review_status 无效", errors)
        snap_x, snap_y = row.get("x_snap"), row.get("y_snap")
        _check(is_blank(snap_x) == is_blank(snap_y),
               f"{label}：x_snap 与 y_snap 必须同时提供或同时留空", errors)
        if not is_blank(snap_x):
            _number(errors, snap_x, f"{label} x_snap")
            _number(errors, snap_y, f"{label} y_snap")
        if as_int(row.get("active")) == 1:
            active += 1
    if not active:
        errors.append("至少需要一个 active=1 的桥位")
    return errors


# --------------------------------------------------------------------- parameters


def validate_parameters(rows, require_hms_inputs=False):
    """Validate the adopted parameter table.

    ``require_hms_inputs`` is used by the HMS stages: they need an adopted area,
    CN and lag for every active bridge. Unknown values must stay blank; a zero is
    never an acceptable stand-in for "not known".
    """
    errors: list[str] = []
    if not rows:
        return ["参数表为空"]
    seen = set()
    for index, row in enumerate(rows, 1):
        bridge_id = str(row.get("bridge_id") or "")
        label = f"参数 {bridge_id or '#' + str(index)}"
        if bridge_id in seen:
            errors.append(f"{label}：重复")
        seen.add(bridge_id)
        for key, low in (("area_geometry_km2", 0), ("area_hms_input_km2", 0),
                         ("longest_path_m", 0), ("z_up_m", None), ("z_out_m", None),
                         ("path_slope_m_m", 0), ("basin_slope_pct", 0), ("z_min_m", None),
                         ("z_mean_m", None), ("z_max_m", None), ("ia_mm", 0),
                         ("lag_min", 0), ("prf", 0)):
            required = require_hms_inputs and key in ("area_hms_input_km2", "lag_min", "prf")
            _number(errors, row.get(key), f"{label}.{key}", required=required, low=low)
        if require_hms_inputs:
            _number(errors, row.get("cn"), f"{label}.cn", low=30, high=100)
        else:
            cn = row.get("cn")
            if not is_blank(cn):
                _number(errors, cn, f"{label}.cn", low=30, high=100)
        if not is_blank(row.get("impervious_pct")):
            _number(errors, row.get("impervious_pct"), f"{label}.impervious_pct", low=0, high=100)
        source = str(row.get("parameter_source") or "")
        _check(source in PARAMETER_SOURCE, f"{label}：parameter_source 无效（{source!r}）", errors)
        status = str(row.get("review_status") or "")
        _check(status in REVIEW_STATUS, f"{label}：review_status 无效（{status!r}）", errors)
        if source == "pending" and require_hms_inputs:
            errors.append(f"{label}：parameter_source=pending 不能进入 HMS 计算")
    return errors


# ---------------------------------------------------------------------- scenarios


def normalise_scenarios(rows):
    out = []
    for row in rows:
        item = {k: row.get(k) for k in SCENARIO_FIELDS}
        item["scenario_id"] = str(item.get("scenario_id") or "").strip()
        item["evidence_status"] = str(item.get("evidence_status") or "").strip() or "not_run"
        out.append(item)
    return out


def validate_scenarios(rows):
    errors: list[str] = []
    if not rows:
        return ["工况表为空"]
    seen = set()
    for index, row in enumerate(rows, 1):
        scenario_id = str(row.get("scenario_id") or "")
        label = f"工况 {scenario_id or '#' + str(index)}"
        _check(bool(scenario_id) and _match(scenario_id, _ID), f"{label}：scenario_id 无效", errors)
        if scenario_id in seen:
            errors.append(f"{label}：重复")
        seen.add(scenario_id)
        _number(errors, row.get("T_year"), f"{label}.T_year", low=1, integer=True)
        _number(errors, row.get("D_min"), f"{label}.D_min", low=1, integer=True)
        _number(errors, row.get("rain_total_mm"), f"{label}.rain_total_mm", low=0)
        _number(errors, row.get("dt_rain_min"), f"{label}.dt_rain_min", low=1, integer=True)
        _number(errors, row.get("dt_compute_min"), f"{label}.dt_compute_min", low=1, integer=True)
        _iso_datetime(errors, row.get("start"), f"{label}.start")
        _iso_datetime(errors, row.get("end"), f"{label}.end")
        for key in ("basin_name", "met_name", "control_name", "gage_name", "run_name"):
            value = str(row.get(key) or "")
            _check(_match(value, _HMS_NAME), f"{label}.{key} 必须是 ASCII 名称", errors)
        _check(row.get("evidence_status") in EVIDENCE_STATUS,
               f"{label}：evidence_status 无效", errors)
        # Manual B:239/B:824: the 15 % design factor must be applied exactly once and
        # the fact recorded, so Excel, the generator and HMS cannot each multiply it.
        factor = row.get("design_factor_applied")
        if not is_blank(factor):
            _check(as_int(factor) in (0, 1),
                   f"{label}：design_factor_applied 必须是 0 或 1", errors)
    return errors


# ------------------------------------------------------------------ series/stats


#: ``series.csv`` carries the flow series of every case. HEC-HMS also writes the
#: loss and the excess of each subbasin into the output DSS; those records are
#: the only independent observation of the water balance, so they may sit next
#: to the flow rows and are told apart by pathname, type and unit. Every other
#: row must still be a flow row.
AUX_SERIES_PATHNAMES = ("PRECIP-LOSS", "PRECIP-EXCESS")
AUX_SERIES_TYPES = ("PER-CUM", "INST-CUM")
AUX_SERIES_UNITS = ("MM",)


def is_auxiliary_series_row(row):
    """True when a ``series.csv`` row is an HMS loss/excess record, not a flow."""
    pathname = str(row.get("pathname") or "").upper()
    return (any(name in pathname for name in AUX_SERIES_PATHNAMES)
            and str(row.get("data_type") or "").upper() in AUX_SERIES_TYPES
            and str(row.get("units") or "").upper() in AUX_SERIES_UNITS)


def validate_series(rows):
    errors: list[str] = []
    if not rows:
        return ["时序表为空"]
    last: dict[tuple, float] = {}
    for index, row in enumerate(rows, 1):
        key = (row.get("scenario_id"), row.get("bridge_id"))
        auxiliary = is_auxiliary_series_row(row)
        if auxiliary:
            # Loss and excess share the time axis of the flow, so each kind is
            # checked on its own instead of against the flow rows.
            kind = "LOSS" if "PRECIP-LOSS" in str(row.get("pathname") or "").upper() else "EXCESS"
            key = key + (kind,)
        elapsed = _number(errors, row.get("elapsed_min"), f"时序 #{index} elapsed_min")
        if elapsed is not None and key in last and elapsed <= last[key]:
            errors.append(f"时序 #{index}：{key} 的 elapsed_min 未严格递增")
        if elapsed is not None:
            last[key] = elapsed
        flow = row.get("Q_m3s")
        if not is_blank(flow):
            _number(errors, flow, f"时序 #{index} Q_m3s")
        if not auxiliary:
            _check(str(row.get("data_type") or "").upper() in ("INST-VAL", "PER-AVER"),
                   f"时序 #{index}：data_type 必须是 INST-VAL 或 PER-AVER", errors)
            _check(str(row.get("units") or "").upper() in ("M3/S", "M3/SEC"),
                   f"时序 #{index}：units 必须是 m3/s", errors)
        _check(bool(str(row.get("source_file_sha256") or "").strip()),
               f"时序 #{index}：缺少 source_file_sha256", errors)
    return errors


def validate_statistics(rows):
    errors: list[str] = []
    if not rows:
        return ["统计表为空"]
    seen = set()
    for index, row in enumerate(rows, 1):
        key = (row.get("run_id"), row.get("scenario_id"), row.get("bridge_id"))
        label = f"统计 #{index} {key}"
        if key in seen:
            errors.append(f"{label}：键重复")
        seen.add(key)
        status = str(row.get("evidence_status") or "")
        _check(status in EVIDENCE_STATUS, f"{label}：evidence_status 无效", errors)
        if status == "peak_only":
            for field in ("t_peak_min", "V_m3"):
                if not is_blank(row.get(field)):
                    errors.append(f"{label}：peak_only 案例的 {field} 必须为空")
        if status == "not_run":
            for field in ("Qpeak_m3s", "t_peak_min", "V_m3"):
                if not is_blank(row.get(field)):
                    errors.append(f"{label}：not_run 案例的 {field} 必须为空")
        if status == "complete":
            _number(errors, row.get("Qpeak_m3s"), f"{label}.Qpeak_m3s", low=0)
            _number(errors, row.get("t_peak_min"), f"{label}.t_peak_min", low=0)
            _number(errors, row.get("V_m3"), f"{label}.V_m3", low=0)
    return errors


def require_valid(errors, what):
    if errors:
        raise ContractError(f"{what} 不满足数据契约：" + "；".join(errors[:12]))
    return True


@dataclass(frozen=True)
class Check:
    """One verification result. ``needs_review`` is not a pass."""

    id: str
    status: str
    detail: str = ""

    def __post_init__(self):
        if self.status not in CHECK_STATUS:
            raise ContractError(f"检查状态无效：{self.status}")

    def as_dict(self):
        return {"id": self.id, "status": self.status, "detail": self.detail}


def worst_status(checks: Iterable[Check]):
    """The most severe status among checks; ``pass`` when there are none."""
    order = {"pass": 0, "warn": 1, "needs_review": 2, "fail": 3}
    worst = "pass"
    for check in checks:
        if order[check.status] > order[worst]:
            worst = check.status
    return worst


def checks_from_dicts(items: Sequence[dict]):
    return [Check(item["id"], item["status"], item.get("detail", "")) for item in items]
