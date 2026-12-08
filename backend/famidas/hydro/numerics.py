"""Pure numeric kernels shared by the rainfall, validation and report stages.

No file I/O here: every function takes numbers and returns numbers so the
hydrology can be unit-tested without QGIS, HEC-HMS or a DEM.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

SECONDS_PER_MINUTE = 60


def design_depth_mm(return_period_year, duration_min, formula):
    """P(T,D) = factor * a * T**b_T * D**b_D, in mm (T in years, D in minutes)."""
    if return_period_year <= 0 or duration_min <= 0:
        raise ValueError("重现期与历时必须为正")
    factor = float(formula.get("factor", 1.0) or 1.0)
    depth = factor * float(formula["a"]) * (return_period_year ** float(formula["b_T"])) \
        * (duration_min ** float(formula["b_D"]))
    if not math.isfinite(depth) or depth < 0:
        raise ValueError("设计雨量计算结果无效")
    return depth


def uniform_increments(total_mm, duration_min, dt_min, window_min):
    """Incremental depths for a uniform storm, padded with zeros to the window.

    Returns one value per interval; the first ``duration_min / dt_min`` values
    carry the storm. Interval stamps are end-of-interval (HEC-DSS PER-CUM).
    """
    counts = (duration_min, dt_min, window_min)
    if any(type(x) is not int or x <= 0 for x in counts):
        raise ValueError("历时、步长与窗口必须为正整数")
    if duration_min > window_min:
        raise ValueError("降雨历时超过计算窗口")
    if duration_min % dt_min or window_min % dt_min:
        raise ValueError("降雨历时与窗口都必须能被雨量步长整除")
    total_mm = float(total_mm)
    if not math.isfinite(total_mm) or total_mm < 0:
        raise ValueError("总雨量无效")
    wet = duration_min // dt_min
    every = window_min // dt_min
    increments = [total_mm / wet] * wet + [0.0] * (every - wet)
    if not math.isclose(math.fsum(increments), total_mm, rel_tol=1e-12, abs_tol=1e-10):
        raise ValueError("增量雨量之和与总雨量不一致")
    return increments


def interval_end_times(start_iso, dt_min, count):
    """ISO stamps of the end of each interval, starting from ``start_iso``."""
    start = datetime.fromisoformat(start_iso)
    return [(start + timedelta(minutes=dt_min * (i + 1))).isoformat() for i in range(count)]


def peak_and_volume(values, dt_seconds, data_type="INST-VAL"):
    """Peak, index of the peak and volume in m3.

    ``INST-VAL`` (instantaneous flow) is integrated with the trapezoid rule;
    ``PER-AVER`` (interval average) is summed as value x interval. A missing
    value is an error, never a zero.
    """
    if not values:
        raise ValueError("流量序列为空")
    if dt_seconds <= 0:
        raise ValueError("时间步长必须为正")
    if any(v is None or not math.isfinite(float(v)) for v in values):
        raise ValueError("流量序列含缺测或非有限值，不能积分")
    numbers = [float(v) for v in values]
    peak = max(numbers)
    peak_index = numbers.index(peak)
    kind = str(data_type).upper()
    if kind == "INST-VAL":
        volume = sum((numbers[i] + numbers[i + 1]) / 2 * dt_seconds for i in range(len(numbers) - 1))
    elif kind == "PER-AVER":
        volume = sum(v * dt_seconds for v in numbers)
    else:
        raise ValueError(f"不支持的数据类型：{data_type}")
    return {"peak": peak, "peak_index": peak_index, "volume_m3": volume}


def scs_storage_mm(cn):
    """Potential maximum retention S (mm) of the SCS curve number method."""
    if not 30 <= float(cn) <= 100:
        raise ValueError("CN 必须在 30–100 之间")
    return 25400.0 / float(cn) - 254.0


def scs_initial_abstraction_mm(cn, ratio=0.2):
    return ratio * scs_storage_mm(cn)


def scs_cumulative_excess_mm(cumulative_rain_mm, cn, ia_mm=None):
    """Cumulative direct runoff depth for a cumulative rainfall series.

    P and Pe are cumulative depths. Incremental excess is the difference of
    neighbours; the initial abstraction is deducted once, not per interval.
    """
    storage = scs_storage_mm(cn)
    abstraction = scs_initial_abstraction_mm(cn) if ia_mm is None else float(ia_mm)
    result = []
    for depth in cumulative_rain_mm:
        p = float(depth)
        if p <= abstraction:
            result.append(0.0)
        else:
            result.append((p - abstraction) ** 2 / (p - abstraction + storage))
    return result


def incremental_from_cumulative(values):
    return [values[0]] + [values[i] - values[i - 1] for i in range(1, len(values))]


def cumulative_from_incremental(values):
    total, out = 0.0, []
    for value in values:
        total += float(value)
        out.append(total)
    return out


def expected_direct_volume_m3(area_km2, excess_mm):
    """Volume of direct runoff for an area (km2) and excess depth (mm)."""
    if area_km2 <= 0 or excess_mm < 0:
        raise ValueError("面积必须为正、净雨不能为负")
    return 1000.0 * float(area_km2) * float(excess_mm)


def relative_deviation_pct(value, expected):
    """Percentage deviation, or ``None`` when the expectation is zero."""
    if expected == 0:
        return None
    return 100.0 * (float(value) - float(expected)) / float(expected)


def tail_ratio(values, peak=None):
    """Last value over the peak: a quick indicator of an unfinished recession."""
    if not values:
        return None
    numbers = [float(v) for v in values if v is not None]
    if not numbers:
        return None
    top = max(numbers) if peak is None else float(peak)
    if top <= 0:
        return None
    return numbers[-1] / top


def time_of_peak_min(values, dt_min, start_index=0):
    """Elapsed minutes of the peak, counted from the first sample."""
    if not values:
        return None
    numbers = [float(v) for v in values]
    return (start_index + numbers.index(max(numbers))) * dt_min
