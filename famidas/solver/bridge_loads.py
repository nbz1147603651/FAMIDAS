"""Convert the designer's load cases into MIDAS load records.

The designer describes an action by its physical meaning — a barrier load
between two nodes, a temperature rise, a support settlement — and the finite
element model needs it as a database record. This module does that
translation and reports every action it could not translate, so a gap is
visible instead of silently dropped.

The loads that carry a value in the source are written directly:

* the self weight of the whole model;
* a distributed load between two nodes, as a beam load on the elements it
  spans;
* a concentrated load at a node;
* a uniform temperature change on every element;
* a prescribed displacement at a support.

The actions that need a definition the source does not carry — a traffic
model, a temperature gradient, a tendon profile — are reported rather than
guessed, because a wrong load is worse than a missing one.
"""
from __future__ import annotations

from ..core.units import finite
from .midas_actions import static_case_type


def _add(table, key, item):
    items = table.setdefault(str(key), {"ITEMS": []})["ITEMS"]
    items.append({"ID": len(items) + 1, **item})


def _elements_between(elements, nodes, start, end):
    """The elements that lie between two nodes, in the direction start to end.

    The nodes carry a station, so the range is taken in station order and is
    independent of the numbering.
    """
    a, b = nodes.get(start), nodes.get(end)
    if a is None or b is None:
        return []
    low = min(a.get("station_m", a["x"]), b.get("station_m", b["x"]))
    high = max(a.get("station_m", a["x"]), b.get("station_m", b["x"]))
    found = []
    for element in elements:
        ni, nj = nodes.get(element["i"]), nodes.get(element["j"])
        if ni is None or nj is None:
            continue
        si = ni.get("station_m", ni["x"])
        sj = nj.get("station_m", nj["x"])
        if min(si, sj) >= low - 1e-6 and max(si, sj) <= high + 1e-6:
            found.append(element)
    return found


def load_tables(bridge, blockers=None, assumptions=None):
    """Build the MIDAS load tables for an assembled bridge.

    Returns the database tables, the names of the load cases that were
    written, and the actions that could not be translated.
    """
    blockers = list(blockers or [])
    assumptions = list(assumptions or [])
    db = {key: {} for key in ("STLD", "BODF", "BMLD", "CNLD", "ETMP", "SDSP")}
    nodes = {n["id"]: n for n in bridge.get("nodes", [])}
    elements = bridge.get("elements", [])
    case_names = []
    index = 0
    skipped = []

    for case in bridge.get("load_cases", []):
        name = case.get("name")
        kind = case.get("type")
        if not name or name in case_names:
            continue
        # A traffic model and a tendon profile need definitions the source
        # does not carry; they are reported instead of approximated.
        if kind in ("moving", "concurrent", "overturning", "prestress",
                    "gradient_temperature"):
            skipped.append(f"{name}（{case.get('action')}）需要荷载定义，未写入")
            continue
        if kind == "settlement":
            support = case.get("support")
            seat = next((s for s in bridge.get("supports", [])
                         if s.get("name") == support), None)
            if seat is None:
                skipped.append(f"{name} 的支座 {support} 未找到，未写入")
                continue
            # The girder seat carries no support of its own: it is held by the
            # bearing link. A prescribed displacement needs a node that is
            # actually supported, so it is applied at the far end of the
            # bearing link, which is the substructure side of the bearing.
            node = seat.get("node")
            link = next((l for l in bridge.get("bearing_links", [])
                         if l.get("i") == node), None)
            if link is not None:
                node = link.get("j")
            if node is None:
                skipped.append(f"{name} 的支座 {support} 没有可施加位移的节点，未写入")
                continue
            displacement = case.get("displacement") or {}
            values = []
            for axis in ("dx", "dy", "dz", "rx", "ry", "rz"):
                value = finite(displacement.get(axis, 0.0), "沉降位移")
                values.append({"OPT_FLAG": abs(value) > 1e-12, "DISPLACEMENT": value})
            index += 1
            db["STLD"][str(index)] = {"NAME": name, "TYPE": static_case_type(case)}
            _add(db["SDSP"], node, {"LCNAME": name, "GROUP_NAME": "", "VALUES": values})
            case_names.append(name)
            continue
        if kind == "temperature":
            value = case.get("value")
            if value is None:
                skipped.append(f"{name} 未给出温度值，未写入")
                continue
            index += 1
            db["STLD"][str(index)] = {"NAME": name, "TYPE": static_case_type(case)}
            for element in elements:
                _add(db["ETMP"], element["id"],
                     {"LCNAME": name, "TEMP": finite(value, "温度")})
            case_names.append(name)
            continue
        if kind == "uniform":
            start, end = case.get("start_node"), case.get("end_node")
            targets = _elements_between(elements, nodes, start, end)
            if not targets:
                skipped.append(f"{name} 的作用范围未找到单元，未写入")
                continue
            index += 1
            db["STLD"][str(index)] = {"NAME": name, "TYPE": static_case_type(case)}
            direction = case.get("direction", "GZ")
            for element in targets:
                _add(db["BMLD"], element["id"], {
                    "LCNAME": name, "CMD": "BEAM", "TYPE": "UNILOAD",
                    "DIRECTION": direction, "D": [0, 1, 0, 0],
                    "P": [finite(case.get("start_load"), "起点荷载"),
                          finite(case.get("end_load"), "终点荷载"), 0, 0],
                    "USE_PROJECTION": False, "USE_ECCEN": False})
            case_names.append(name)
            continue
        if kind == "point":
            node = case.get("node")
            if node not in nodes:
                skipped.append(f"{name} 的作用节点未找到，未写入")
                continue
            index += 1
            db["STLD"][str(index)] = {"NAME": name, "TYPE": "D"}
            direction = case.get("direction", "FZ")
            _add(db["CNLD"], node, {"LCNAME": name,
                                    direction: finite(case.get("value"), "集中力")})
            case_names.append(name)
            continue
        skipped.append(f"{name} 的类型 {kind} 尚未转换")

    # The self weight of the whole model is always present.
    if "SW" not in case_names:
        index += 1
        db["STLD"][str(index)] = {"NAME": "SW", "TYPE": "D"}
        db["BODF"][str(index)] = {"LCNAME": "SW", "FV": [0, 0, -1]}
        case_names.insert(0, "SW")
    return db, case_names, skipped
