# -*- coding: utf-8 -*-
"""Read time series out of a HEC-DSS file into a CSV file.

Parameter file (JSON)::

    {
      "dss_path": "...",
      "pathnames": ["/A/B/C//1Minute/RUN:R/", ...],
      "out_csv": "...",
      "result_path": "...",
      "scenario_id": "T100_D360",
      "bridge_id": "M2"
    }

The CSV columns are ``hec_time,value,units,type,pathname``.  ``hec_time`` is
an ISO-8601 timestamp; a missing measurement is written as an empty value
and counted in the result file - it is never replaced by zero.
"""
import csv
import os
import sys
import traceback

script_dir = os.environ.get("FAMIDAS_JYTHON_DIR", "")
if not script_dir and sys.argv and sys.argv[0]:
    script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
if script_dir and script_dir not in sys.path:
    sys.path.insert(0, script_dir)

from _common import (load_params, dump_result, describe, hec_minutes_to_iso,  # noqa: E402
                     is_missing)

COLUMNS = ["hec_time", "value", "units", "type", "pathname"]

PARAMS = load_params()


def main():
    params = PARAMS
    from hec.heclib.dss import HecDss

    dss_path = params["dss_path"]
    pathnames = list(params.get("pathnames") or [])
    out_csv = params["out_csv"]
    summary = []
    dss = HecDss.open(dss_path)
    try:
        handle = open(out_csv, "w")
        try:
            writer = csv.writer(handle)
            writer.writerow(COLUMNS)
            for pathname in pathnames:
                record = dss.get(pathname)
                if record is None:
                    summary.append({"pathname": pathname, "read": False,
                                    "error": "record not found"})
                    continue
                info = describe(record)
                values = list(record.values)
                times = list(record.times)
                missing = 0
                for index in range(len(values)):
                    value = values[index]
                    if is_missing(value):
                        missing += 1
                        text = ""
                    else:
                        text = "%.6f" % float(value)
                    writer.writerow([hec_minutes_to_iso(int(times[index])), text,
                                     info["units"], info["type"], pathname])
                summary.append({"pathname": pathname, "read": True,
                                "type": info["type"], "units": info["units"],
                                "number_values": info["number_values"],
                                "rows_written": len(values), "missing": missing,
                                "start": info["start"], "end": info["end"],
                                "interval_minutes": info["interval_minutes"]})
        finally:
            handle.close()
    finally:
        dss.close()

    dump_result(params["result_path"], {"ok": True, "dss_path": dss_path,
                                        "out_csv": out_csv, "series": summary,
                                        "scenario_id": params.get("scenario_id", ""),
                                        "bridge_id": params.get("bridge_id", "")})
    print "[extract] %s -> %s series=%d" % (dss_path, out_csv, len(summary))


try:
    main()
except:
    # an error of HEC-HMS reaches Jython as org.python.core.Py.JavaError,
    # which is not a Python Exception: the result file has to record the
    # failure as well
    dump_result(PARAMS["result_path"],
                {"ok": False, "error": traceback.format_exc(),
                 "dss_path": PARAMS.get("dss_path", ""), "series": [],
                 "scenario_id": PARAMS.get("scenario_id", ""),
                 "bridge_id": PARAMS.get("bridge_id", "")})
    traceback.print_exc()
    raise
