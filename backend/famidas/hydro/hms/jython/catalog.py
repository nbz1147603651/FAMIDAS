# -*- coding: utf-8 -*-
"""List every record of a HEC-DSS file with its type, unit and time span.

Parameter file (JSON)::

    {
      "dss_path": "...",
      "out_csv": "...",        # catalogue, one row per record
      "result_path": "...",
      "scenario_id": "T100_D360",
      "details": true          # read every record to get type and unit
    }

The catalogue CSV has the columns ``scenario_id,dss_file,pathname,type,units,
start,end,number_values,interval_minutes``.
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

from _common import load_params, dump_result, describe  # noqa: E402

COLUMNS = ["scenario_id", "dss_file", "pathname", "type", "units", "start", "end",
           "number_values", "interval_minutes"]

PARAMS = load_params()


def main():
    params = PARAMS
    from hec.heclib.dss import HecDss

    dss_path = params["dss_path"]
    scenario_id = params.get("scenario_id", "")
    out_csv = params["out_csv"]
    details = bool(params.get("details", True))
    rows = []
    dss = HecDss.open(dss_path)
    try:
        catalogue = list(dss.getCatalogedPathnames(1))
        for pathname in catalogue:
            row = {"scenario_id": scenario_id, "dss_file": os.path.basename(dss_path),
                   "pathname": pathname, "type": "", "units": "", "start": "",
                   "end": "", "number_values": "", "interval_minutes": ""}
            if details:
                try:
                    record = dss.get(pathname)
                except Exception:
                    record = None
                if record is not None:
                    info = describe(record)
                    row.update({"type": info["type"], "units": info["units"],
                                "start": info["start"], "end": info["end"],
                                "number_values": info["number_values"],
                                "interval_minutes": info["interval_minutes"]})
            rows.append(row)
    finally:
        dss.close()

    handle = open(out_csv, "w")
    try:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow([row[column] for column in COLUMNS])
    finally:
        handle.close()

    dump_result(params["result_path"], {"ok": True, "dss_path": dss_path,
                                        "records": len(rows), "out_csv": out_csv})
    print "[catalog] %s records=%d" % (dss_path, len(rows))


try:
    main()
except:
    # an error of HEC-HMS reaches Jython as org.python.core.Py.JavaError,
    # which is not a Python Exception: the result file has to record the
    # failure as well, otherwise the caller cannot tell a failed catalogue
    # from a missing one
    dump_result(PARAMS["result_path"],
                {"ok": False, "error": traceback.format_exc(),
                 "dss_path": PARAMS.get("dss_path", ""),
                 "records": 0, "out_csv": PARAMS.get("out_csv", "")})
    traceback.print_exc()
    raise
