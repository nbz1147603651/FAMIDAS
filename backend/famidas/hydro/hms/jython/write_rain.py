# -*- coding: utf-8 -*-
"""Write one rainfall record into a HEC-DSS file and read it back.

Parameter file (JSON)::

    {
      "dss_path": "...",                 # absolute path of the DSS file
      "pathname": "/FAMIDAS/.../",        # pathname of the record
      "values": [ ... ],                 # increment per interval, mm
      "times":  [ ... ],                 # DSS minutes since 31Dec1899
      "units": "MM",
      "type": "PER-CUM",
      "result_path": "..."               # JSON result file
    }

The record is written and then read back; the result file reports the
observed values, times, unit and type so that the backend can refuse a file
that was not stored as intended.
"""
import os
import sys

script_dir = os.environ.get("FAMIDAS_JYTHON_DIR", "")
if not script_dir and sys.argv and sys.argv[0]:
    script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
if script_dir and script_dir not in sys.path:
    sys.path.insert(0, script_dir)

from _common import (load_params, dump_result, describe, parse_pathname,  # noqa: E402
                     normalise_interval, hec_minutes_to_iso)

PARAMS = load_params()


def main():
    params = PARAMS
    result_path = params["result_path"]
    dss_path = params["dss_path"]
    pathname = params["pathname"]
    values = [float(v) for v in params["values"]]
    times = [int(t) for t in params["times"]]

    from hec.heclib.dss import HecDss
    from hec.io import TimeSeriesContainer
    from hec.heclib.util import HecTime

    if len(values) != len(times):
        raise ValueError("雨量值个数与时标个数不一致")

    if params.get("reset", True) and os.path.isfile(dss_path):
        os.remove(dss_path)

    dss = HecDss.open(dss_path)
    try:
        container = TimeSeriesContainer()
        container.fullName = pathname
        container.units = params.get("units", "MM")
        container.type = params.get("type", "PER-CUM")
        container.values = values
        container.times = times
        container.numberValues = len(values)
        container.startTime = times[0]
        container.endTime = times[-1]
        # both spellings have to agree, otherwise the DSS library stores the
        # record with an undefined start time
        container.startHecTime = HecTime(times[0])
        container.endHecTime = HecTime(times[-1])
        dss.put(container)
        dss.done()
    finally:
        dss.close()

    dss = HecDss.open(dss_path)
    try:
        catalogue = list(dss.getCatalogedPathnames(1))
        # a record longer than one day is split into several data block dates;
        # all of them belong to the same logical record and have to be read
        target = parse_pathname(pathname)
        blocks = []
        for item in catalogue:
            parts = parse_pathname(item)
            if (parts["A"] == target["A"] and parts["B"] == target["B"]
                    and parts["C"] == target["C"] and parts["F"] == target["F"]
                    and normalise_interval(parts["E"]) == normalise_interval(target["E"])):
                blocks.append(item)
        read_values = []
        read_times = []
        infos = []
        for item in sorted(blocks):
            stored = dss.get(item)
            if stored is None:
                continue
            infos.append(describe(stored))
            read_values.extend(list(stored.values))
            read_times.extend(list(stored.times))
    finally:
        dss.close()

    # a record longer than one day is stored in several data blocks; the time
    # span of the logical record is the span of all of them, not of the last
    info = None
    if infos:
        info = dict(infos[0])
        info["start_minutes"] = min(item["start_minutes"] for item in infos)
        info["end_minutes"] = max(item["end_minutes"] for item in infos)
        info["number_values"] = len(read_values)
        info["start"] = hec_minutes_to_iso(info["start_minutes"])
        info["end"] = hec_minutes_to_iso(info["end_minutes"])

    value_diff = 0.0
    for index in range(min(len(values), len(read_values))):
        value_diff = max(value_diff, abs(values[index] - float(read_values[index])))
    time_diff = 0
    for index in range(min(len(times), len(read_times))):
        time_diff = max(time_diff, abs(times[index] - int(read_times[index])))

    payload = {
        "ok": (value_diff <= 1e-5 * max(1.0, abs(values[-1] if values else 0.0))
               and time_diff == 0 and len(read_values) == len(values)
               and info is not None
               and info["type"] == params.get("type", "PER-CUM")
               and info["units"] == params.get("units", "MM")),
        "dss_path": dss_path,
        "pathname": pathname,
        "catalogued": catalogue,
        "blocks_read": len(blocks),
        "number_values_written": len(values),
        "number_values_read": len(read_values),
        "max_value_difference": value_diff,
        "max_time_difference_minutes": time_diff,
        "type_written": params.get("type", "PER-CUM"),
        "type_read": info["type"] if info else "",
        "units_written": params.get("units", "MM"),
        "units_read": info["units"] if info else "",
        "start": info["start"] if info else "",
        "end": info["end"] if info else "",
        "interval_minutes": info["interval_minutes"] if info else None,
    }
    dump_result(result_path, payload)
    print "[write_rain] %s -> %s ok=%s" % (pathname, dss_path, payload["ok"])


try:
    main()
except:
    # an error of the DSS library reaches Jython as
    # org.python.core.Py.JavaError, which is not a Python Exception: the
    # result file has to record the failure as well
    import traceback
    dump_result(PARAMS["result_path"],
                {"ok": False, "error": traceback.format_exc(),
                 "dss_path": PARAMS.get("dss_path", ""),
                 "pathname": PARAMS.get("pathname", "")})
    traceback.print_exc()
    raise
