# -*- coding: utf-8 -*-
"""Shared helpers for the HEC-HMS Jython scripts (Jython 2.7 syntax)."""
import json
import os
import sys

#: Value the DSS library stores for a missing measurement.
MISSING = -3.4028234663852886e+38


def script_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    return here


def params_path():
    """Path of the JSON parameter file of the running script.

    The HMS script runner does not forward the script arguments in
    ``sys.argv``, so the backend hands the path over in an environment
    variable.
    """
    import os

    path = os.environ.get("FAMIDAS_HMS_PARAMS", "")
    if not path and len(sys.argv) > 1:
        path = sys.argv[1]
    if not path:
        raise ValueError("未找到脚本参数文件（FAMIDAS_HMS_PARAMS）")
    return path


def load_params(path=None):
    target = path or params_path()
    stream = open(target, "r")
    try:
        return json.load(stream)
    finally:
        stream.close()


def dump_result(path, payload):
    stream = open(path, "w")
    try:
        stream.write(json.dumps(payload, ensure_ascii=True, indent=2, default=str))
    finally:
        stream.close()


def is_missing(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return True
    return number <= MISSING / 2.0


def hec_minutes_to_iso(minutes):
    """Convert the DSS time (minutes since 31Dec1899 00:00) to an ISO string."""
    from datetime import datetime, timedelta
    moment = datetime(1899, 12, 31) + timedelta(minutes=int(minutes))
    return moment.isoformat()


def iso_to_hec_minutes(text):
    """Convert an ISO timestamp to the DSS time (minutes since 31Dec1899)."""
    from hec.heclib.util import HecTime
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    stamp = text.strip().replace("T", " ")
    date_part, _, time_part = stamp.partition(" ")
    try:
        year = int(date_part[0:4])
        month = months.index(date_part[5:8]) + 1
        day = int(date_part[8:10])
        hh = int(time_part[0:2]) if time_part else 0
        mm = int(time_part[3:5]) if len(time_part) >= 5 else 0
    except Exception:
        raise ValueError("无法解析时间：%s" % text)
    hec_text = "%02d%s%04d %02d:%02d" % (day, months[month - 1], year, hh, mm)
    return int(HecTime(hec_text).minutes)


def open_dss(path, create=True):
    """Open a DSS file for reading and writing."""
    from hec.heclib.dss import HecDss
    if not create and not os.path.isfile(path):
        raise IOError("DSS 文件不存在：%s" % path)
    return HecDss.open(path)


_INTERVAL_UNITS = (("SECOND", "Second"), ("MIN", "Minute"), ("HOUR", "Hour"),
                   ("DAY", "Day"), ("WEEK", "Week"), ("MONTH", "Month"),
                   ("YEAR", "Year"))


def normalise_interval(text):
    """``5MIN`` -> ``5Minute`` (the spelling the DSS library uses)."""
    if text is None:
        return ""
    cleaned = str(text).strip()
    digits = ""
    unit = ""
    for char in cleaned:
        if char.isdigit():
            digits += char
        elif not char.isspace():
            unit += char.upper()
    if not digits:
        raise ValueError("无法识别的 DSS 时间间隔：%s" % text)
    for prefix, canonical in _INTERVAL_UNITS:
        if unit.startswith(prefix) or (not unit and prefix == "MIN"):
            return "%d%s" % (int(digits), canonical)
    raise ValueError("无法识别的 DSS 时间间隔单位：%s" % text)


def parse_pathname(pathname):
    """Split a DSS pathname into its six parts."""
    text = str(pathname).strip()
    if not text.startswith("/"):
        raise ValueError("DSS pathname 必须以 '/' 开头：%s" % pathname)
    body = text[1:]
    if body.endswith("/"):
        body = body[:-1]
    parts = body.split("/")
    if len(parts) > 6:
        raise ValueError("DSS pathname 段数超过 6：%s" % pathname)
    parts += [""] * (6 - len(parts))
    names = ("A", "B", "C", "D", "E", "F")
    return dict((names[index], parts[index].strip()) for index in range(6))


def describe(record):
    """Type, unit and time span of one time series."""
    from hec.heclib.util import HecTime
    start = int(record.startTime)
    end = int(record.endTime)
    times = list(record.times)
    interval = None
    if len(times) > 1:
        interval = int(times[1]) - int(times[0])
    return {
        "type": str(record.type),
        "units": str(record.units),
        "number_values": int(record.numberValues),
        "start": hec_minutes_to_iso(start),
        "end": hec_minutes_to_iso(end),
        "start_minutes": start,
        "end_minutes": end,
        "interval_minutes": interval,
    }
