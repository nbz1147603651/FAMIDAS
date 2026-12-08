"""Write the component files of a HEC-HMS 4.14 project.

The file syntax is taken from the four example projects shipped in
``samples.zip`` of HEC-HMS 4.14 (``castro``, ``river_bend``, ``tenk``,
``tifton``); the snippets that are not covered by the examples were measured
on this machine by opening and computing a generated project with HMS 4.14
and comparing the output with an independent water balance:

* the curve number loss method is written as ``LossRate: SCS`` with the
  parameter keys ``Curve Number`` and ``Initial Abstraction``;
* the single record HEC-DSS gage needs the ``Last Modified Date`` /
  ``Last Modified Time`` pair;
* the SCS unit hydrograph of HMS 4.14 has no key for the peak discharge
  factor, so the parameter is adopted but not written.

Every writer is a pure function that returns text, so the syntax can be
unit tested without HEC-HMS.  The matching ``parse_*`` functions read the
generated files back, which is what the S08 stage uses for its field by
field comparison.
"""
from __future__ import annotations

import re
from datetime import datetime

from ..contracts import ContractError

#: Version stamp written into every component file.
HMS_VERSION = "4.14"

_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")


def hms_date(value=None):
    """``6 December 2026`` - the date spelling used inside HMS files."""
    moment = value or datetime.now()
    return f"{moment.day} {_MONTHS[moment.month - 1]} {moment.year}"


def hms_time(value=None):
    """``20:19:00`` - the time spelling used inside HMS files."""
    moment = value or datetime.now()
    return moment.strftime("%H:%M:%S")


def control_time(value):
    """``00:00`` - the control-specification time spelling (no seconds)."""
    return value.strftime("%H:%M")


def element_name(bridge_id):
    """``S_M2`` - the HMS element name of a bridge (ASCII, unique)."""
    text = str(bridge_id).strip()
    if not text:
        raise ContractError("bridge_id 为空，无法生成 HMS 元素名")
    safe = re.sub(r"[^A-Za-z0-9_]", "_", text)
    # the name has to start with a letter; the "S_" prefix is added once
    if not safe[0].isalpha():
        safe = "S_" + safe
    if not safe.startswith("S_"):
        safe = "S_" + safe
    return safe


def junction_name(bridge_id):
    return "J_" + element_name(bridge_id)[2:]


# --------------------------------------------------------------------- project


def hms_project_file(project_name, *, description, basin_name, basin_file,
                     met_name, met_file, control_name, control_file,
                     dss_file, time_zone="GMT", modified=None):
    """The ``.hms`` project file: the index of the other component files."""
    date, time = hms_date(modified), hms_time(modified)
    return f"""Project: {project_name}
     Description: {description}
     Version: {HMS_VERSION}
     Filepath Separator: \\
     DSS File Name: {dss_file}
     Time Zone ID: {time_zone}
End:

Precipitation: {met_name}
     Filename: {met_file}
     Description: {description}
     Last Modified Date: {date}
     Last Modified Time: {time}
End:

Basin: {basin_name}
     Filename: {basin_file}
     Description: {description}
     Last Modified Date: {date}
     Last Modified Time: {time}
End:

Control: {control_name}
     FileName: {control_file}
     Description: {description}
     Last Modified Date: {date}
     Last Modified Time: {time}
End:
"""


# ----------------------------------------------------------------------- basin


def _value(value):
    """The text of a numeric field: an unknown value stays empty."""
    return "" if value is None else value


def basin_file(basin_name, subbasins, *, description="FAMIDAS hydrology",
               unit_system="Metric", modified=None):
    """The ``.basin`` file: one subbasin per bridge, one junction per bridge.

    ``subbasins`` is a list of dicts with the keys ``name``, ``area_km2``,
    ``curve_number``, ``initial_abstraction``, ``lag_min`` and
    ``impervious_pct``.

    The loss method is the curve number method of HEC-HMS 4.14.  In the
    component file it is spelled ``LossRate: SCS``; HEC-HMS itself names it
    "SCS Curve Number loss method" in the run log (measured, see
    ``templates/README.md``).  Its parameter keys are ``Curve Number`` and
    ``Initial Abstraction``; both are kept by HEC-HMS when it rewrites the
    file.

    The peak discharge factor of the SCS unit hydrograph has no key in
    HEC-HMS 4.14 and is therefore not part of this block.
    """
    date, time = hms_date(modified), hms_time(modified)
    blocks = []
    for index, sub in enumerate(subbasins):
        junction = sub.get("junction") or junction_name(sub["name"][2:])
        canvas_x = 100.0 + 200.0 * index
        canvas_y = 100.0
        if sub.get("curve_number") is None or sub.get("initial_abstraction") is None:
            raise ContractError(
                f"子流域 {sub['name']} 缺少损失参数"
                "（curve_number / initial_abstraction）")
        blocks.append(f"""Subbasin: {sub['name']}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Canvas X: {canvas_x}
     Canvas Y: {canvas_y}
     Area: {_value(sub['area_km2'])}
     Downstream: {junction}

     Discretization: None

     Canopy: None
     Allow Simultaneous Precip Et: No
     Plant Uptake Method: Simple

     Surface: None

     LossRate: SCS
     Percent Impervious Area: {_value(sub.get('impervious_pct', 0))}
     Curve Number: {_value(sub['curve_number'])}
     Initial Abstraction: {_value(sub['initial_abstraction'])}

     Transform: SCS
     Lag: {_value(sub['lag_min'])}
     Unitgraph Type: STANDARD

     Baseflow: None
End:
""")
        blocks.append(f"""Junction: {junction}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Canvas X: {canvas_x}
     Canvas Y: {canvas_y - 50.0}
     Computation Point: Yes
End:
""")
    body = "\n".join(blocks)
    return f"""Basin: {basin_name}
     Description: {description}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Version: {HMS_VERSION}
     Filepath Separator: \\
     Unit System: {unit_system}
     Missing Flow To Zero: No
     Enable Flow Ratio: No
     Compute Local Flow At Junctions: No
     Unregulated Output Required: No

     Enable Sediment Routing: No
End:

{body}"""


# ------------------------------------------------------------------ met model


def met_file(met_name, basin_name, gage_name, *, subbasins=None,
             description="FAMIDAS rainfall", unit_system="Metric",
             precip_method="Weighted Gages", modified=None):
    """The ``.met`` file: one precipitation gage, missing data is an error.

    ``Set Missing Data to Default: No`` makes HEC-HMS abort the run when the
    rainfall record does not cover the control window instead of silently
    substituting a default value.

    ``subbasins`` are the element names of the basin model (``S_M2``,
    ``S_M5``).  HEC-HMS expects one ``Subbasin`` block per element of the
    basin model, each one naming the precipitation gage; a block that names
    the basin model itself leaves every element without rainfall.

    The section order (meteorology, gage, precipitation parameters,
    subbasins) and the weighting keys follow the HEC-HMS 4.14 sample project
    ``castro``; HEC-HMS does not accept the same content in a different
    order.
    """
    date, time = hms_date(modified), hms_time(modified)
    names = list(subbasins or [])
    blocks = []
    for name in names:
        blocks.append(f"""Subbasin: {name}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Gage: {gage_name}
     Volume Weight: 1
     Temporal Distribution Weight: 1
End:
""")
    body = "\n".join(blocks)
    return f"""Meteorology: {met_name}
     Description: {description}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Version: {HMS_VERSION}
     Unit System: {unit_system}
     Set Missing Data to Default: No
     Precipitation Method: {precip_method}
     Air Temperature Method: None
     Atmospheric Pressure Method: None
     Dew Point Method: None
     Wind Speed Method: None
     Shortwave Radiation Method: None
     Longwave Radiation Method: None
     Snowmelt Method: None
     Evapotranspiration Method: No Evapotranspiration
     Use Basin Model: {basin_name}
End:

Gage: {gage_name}
     Type: Recording
End:

Precip Method Parameters: {precip_method}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Use HEC1 Weighting Scheme: Yes
     Use Indexing: No
     Allow Depth Override: Yes
End:

{body}"""


# ------------------------------------------------------------------- gage file


def gage_file(manager_name, gages, *, description=None, modified=None):
    """The ``.gage`` file: precipitation gages that read one DSS record each.

    ``gages`` is a list of dicts with ``name``, ``dss_path`` (absolute),
    ``pathname``, ``start`` and ``end`` (``datetime``).

    ``description`` defaults to the generic text of this module; a scenario
    specific text is written into every gage block when it is given.

    The ``Last Modified Date`` / ``Last Modified Time`` pair is mandatory:
    without it HEC-HMS 4.14 cannot build the time window of the gage and
    fails while opening the project with
    ``java.time.DateTimeException: Invalid value for EpochDay``.
    """
    date, time = hms_date(modified), hms_time(modified)
    note = description if description else "FAMIDAS design rainfall"
    blocks = []
    for gage in gages:
        blocks.append(f"""Gage: {gage['name']}
     Gage: {gage['name']}
     Gage Type: Precipitation
     Description: {note}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Reference Height Units: Meters
     Reference Height: 0
     Data Source Type: External DSS
     Filename: {gage['dss_path']}
     Pathname: {gage['pathname']}
     Variant: Variant-1
       Start Time: {gage['start'].day} {_MONTHS[gage['start'].month - 1]} {gage['start'].year}, {gage['start'].strftime('%H:%M')}
       End Time: {gage['end'].day} {_MONTHS[gage['end'].month - 1]} {gage['end'].year}, {gage['end'].strftime('%H:%M')}
     End Variant: Variant-1
End:
""")
    return f"""Gage Manager: {manager_name}
     Gage Manager: {manager_name}
     Version: {HMS_VERSION}
     Filepath Separator: \\
End: 

{chr(10).join(blocks)}"""


# --------------------------------------------------------------- control file


def control_file(control_name, start, end, dt_min, *, description="FAMIDAS control",
                 modified=None):
    """The ``.control`` file: simulation window and computation interval."""
    date, time = hms_date(modified), hms_time(modified)
    return f"""Control: {control_name}
     Description: {description}
     Last Modified Date: {date}
     Last Modified Time: {time}
     Version: {HMS_VERSION}
     Start Date: {start.day} {_MONTHS[start.month - 1]} {start.year}
     Start Time: {control_time(start)}
     End Date: {end.day} {_MONTHS[end.month - 1]} {end.year}
     End Time: {control_time(end)}
     Time Interval: {int(dt_min)}
End:
"""


# -------------------------------------------------------------------- run file


def run_file(run_name, basin_name, met_name, control_name, *, log_file, dss_file,
             description="FAMIDAS simulation run", modified=None):
    """The ``.run`` file: one simulation run."""
    date, time = hms_date(modified), hms_time(modified)
    return f"""Run: {run_name}
     Description: {description}
     Log File: {log_file}
     DSS File: {dss_file}
     Is Save Spatial Results: No
     Last Modified Date: {date}
     Last Modified Time: {time}
     Basin: {basin_name}
     Precip: {met_name}
     Control: {control_name}
     Save State Type: None
     Time-Series Output: Save All
     Time Series Results Manager Start:
     Time Series Results Manager End:
End:
"""


# ------------------------------------------------------------------- read back


_BLOCK_RE = re.compile(r"^([A-Za-z][A-Za-z ]*):\s*(.*)$")


def _blocks(text):
    """Split an HMS component file into ``{kind: {key: value}}`` blocks."""
    out = []
    current = None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw.startswith("     ") or raw.startswith("          "):
            if current is None:
                continue
            stripped = raw.strip()
            match = _BLOCK_RE.match(stripped)
            if match:
                current[match.group(1).strip()] = match.group(2).strip()
            else:
                current.setdefault("_extra", []).append(stripped)
            continue
        match = _BLOCK_RE.match(raw.strip())
        if match:
            current = {match.group(1).strip(): match.group(2).strip()}
            out.append(current)
        else:
            current = None
    return out


def parse_basin(text):
    """Read back the subbasin parameters of a ``.basin`` file."""
    subbasins = {}
    junctions = []
    for block in _blocks(text):
        kind = next(iter(block))
        if kind == "Subbasin":
            name = block["Subbasin"]
            subbasins[name] = {
                "name": name,
                "area_km2": block.get("Area"),
                "downstream": block.get("Downstream"),
                "loss_method": block.get("LossRate"),
                "curve_number": block.get("Curve Number"),
                "initial_abstraction": block.get("Initial Abstraction"),
                "impervious_pct": block.get("Percent Impervious Area"),
                "transform": block.get("Transform"),
                "lag_min": block.get("Lag"),
                "baseflow": block.get("Baseflow"),
            }
        elif kind == "Junction":
            junctions.append(block["Junction"])
    return {"subbasins": subbasins, "junctions": junctions,
            "basin_name": next((b["Basin"] for b in _blocks(text) if "Basin" in b), "")}


def parse_met(text):
    """Read back the precipitation method and the gage of every element.

    Returns ``{"precip_method", "basin_model", "gages": {element: gage}}``.
    """
    method = ""
    basin = ""
    gages = {}
    for block in _blocks(text):
        if "Meteorology" in block:
            method = block.get("Precipitation Method", "")
            # the basin model is declared inside the meteorology block
            basin = block.get("Use Basin Model", "") or basin
        elif "Subbasin" in block:
            name = block["Subbasin"]
            gages[name] = block.get("Gage", "")
        elif "Use Basin Model" in block:
            basin = block["Use Basin Model"]
    return {"precip_method": method, "gages": gages, "basin_model": basin}


def parse_gages(text):
    """Read back every gage of a ``.gage`` file."""
    gages = {}
    for block in _blocks(text):
        if "Gage" in block and block.get("Gage Type"):
            name = block["Gage"]
            gages[name] = {"name": name, "gage_type": block.get("Gage Type"),
                           "data_source": block.get("Data Source Type"),
                           "filename": block.get("Filename"),
                           "pathname": block.get("Pathname")}
    return gages


def parse_control(text):
    """Read back the window and interval of a ``.control`` file."""
    for block in _blocks(text):
        if "Control" in block:
            return {"name": block["Control"], "start_date": block.get("Start Date"),
                    "start_time": block.get("Start Time"),
                    "end_date": block.get("End Date"), "end_time": block.get("End Time"),
                    "interval": block.get("Time Interval")}
    return {}


def parse_runs(text):
    """Read back every simulation run of a ``.run`` file."""
    runs = {}
    for block in _blocks(text):
        if "Run" in block:
            name = block["Run"]
            runs[name] = {"name": name, "basin": block.get("Basin"),
                          "precip": block.get("Precip"), "control": block.get("Control"),
                          "log_file": block.get("Log File"), "dss_file": block.get("DSS File")}
    return runs


def parse_project(text):
    """Read back the component index of a ``.hms`` file."""
    out = {"basins": [], "mets": [], "controls": [], "dss_file": "", "version": ""}
    for block in _blocks(text):
        if "Project" in block:
            out["dss_file"] = block.get("DSS File Name", "")
            out["version"] = block.get("Version", "")
        elif "Basin" in block:
            out["basins"].append((block["Basin"], block.get("Filename")))
        elif "Precipitation" in block:
            out["mets"].append((block["Precipitation"], block.get("Filename")))
        elif "Control" in block:
            out["controls"].append((block["Control"], block.get("FileName")))
    return out
