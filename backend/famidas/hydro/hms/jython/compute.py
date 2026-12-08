# -*- coding: utf-8 -*-
"""Open an HEC-HMS project, compute one simulation run and close it again.

Parameter file (JSON)::

    {
      "project_path": "...",   # absolute path of the .hms file
      "run_name": "R_T100_D360",
      "result_path": "..."
    }

``computeRun`` returns nothing - the result has to be judged from the output
DSS file and the console log, never from a return value.
"""
import os
import sys
import traceback

script_dir = os.environ.get("FAMIDAS_JYTHON_DIR", "")
if not script_dir and sys.argv and sys.argv[0]:
    script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
if script_dir and script_dir not in sys.path:
    sys.path.insert(0, script_dir)

from _common import load_params, dump_result  # noqa: E402


def main():
    params = load_params()
    from hms.model import Project
    from hms import Hms

    project_path = params["project_path"]
    run_name = params["run_name"]
    payload = {"project_path": project_path, "run_name": run_name, "ok": False,
               "error": ""}
    project = None
    try:
        try:
            project = Project.open(project_path)
            payload["project_name"] = str(project.name)
            payload["basins"] = [str(x) for x in project.basinNameList]
            payload["mets"] = [str(x) for x in project.metNameList]
            payload["controls"] = [str(x) for x in project.controlNameList]
            project.computeRun(run_name)
            payload["computed"] = True
        except:
            # an error of HEC-HMS reaches Jython as org.python.core.Py.JavaError,
            # which is not a Python Exception - "except Exception" would not
            # catch it and the result file would never be written
            payload["error"] = traceback.format_exc()
            print payload["error"]
        payload["ok"] = bool(payload.get("computed"))
        # the result file and the console output have to be on disk *before* the
        # engine is shut down: Hms.shutdownEngine() ends the JVM and anything
        # that is still buffered would be lost
        dump_result(params["result_path"], payload)
        print "[compute] %s run=%s ok=%s" % (project_path, run_name, payload["ok"])
        try:
            sys.stdout.flush()
        except:
            pass
    finally:
        if project is not None:
            try:
                project.close()
            except:
                pass
    if not payload["ok"]:
        # the run has to fail visibly: the result file carries the real reason
        # (the exception of HEC-HMS), the exit code tells the caller that
        # nothing was computed.  The engine is not shut down here: an
        # uncaught exception is the only thing that makes the HMS script
        # runner leave with a non-zero exit code (sys.exit is swallowed).
        raise RuntimeError("computeRun 未完成：" + str(payload.get("error"))[:200])
    shutdown = getattr(Hms, "shutdownEngine", None)
    if shutdown is not None:
        try:
            shutdown()
        except:
            pass


main()
