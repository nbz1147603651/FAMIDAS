"""Compose a complete bridge plan: model, loads, analysis and results.

`build_bridge_plan` publishes the geometry and the boundary conditions. This
module adds what a verification run needs on top of it: the static load
cases, the load combinations, the analysis call and the result tables.

Keeping the composition here means a plan can be inspected as a whole before
anything is sent to Civil NX, and the same plan drives both a preview and a
real run.
"""
from __future__ import annotations

from .midas_bridge import build_bridge_plan, request


def combination(name, terms, key="1"):
    """A general load combination.

    `terms` is a list of (case name, analysis type, factor). The record key
    has to be unique across the document, so the caller numbers them.
    """
    return request("LCOM-GEN", "POST", "/db/lcom-gen",
                   {"Assign": {str(key): {"NAME": name, "KIND": "GEN", "ACTIVE": "ACTIVE",
                                          "iTYPE": 0,
                                          "vCOMB": [{"LCNAME": case, "ANAL": analysis,
                                                     "FACTOR": factor}
                                                    for case, analysis, factor in terms]}}})

def result_tables(element_ids, node_ids, support_nodes, case_names):
    """The result tables a verification needs.

    Civil names a load case in a result request by its name followed by the
    analysis type in brackets, so a static case is `NAME(ST)` and a moving
    load case is `NAME(MV)`. A bare name returns an empty table.
    """
    tables = []
    qualified = [f"{name}({analysis})" if analysis else f"{name}(ST)"
                 for name, analysis in case_names]
    for key, name, kind, keys, components, parts in (
        ("beam_forces", "BeamForce", "BEAMFORCE", list(element_ids),
         ["Elem", "Load", "Part", "Axial", "Shear-y", "Shear-z", "Torsion",
          "Moment-y", "Moment-z"], True),
        ("displacements", "Displacements", "DISPLACEMENTG", list(node_ids),
         ["Node", "Load", "DX", "DY", "DZ", "RX", "RY", "RZ"], False),
        ("reactions", "Reactions", "REACTIONG", sorted(set(support_nodes)),
         ["Node", "Load", "FX", "FY", "FZ", "MX", "MY", "MZ"], False),
    ):
        if not keys:
            continue
        argument = {"TABLE_NAME": name, "TABLE_TYPE": kind,
                    "UNIT": {"FORCE": "kN", "DIST": "m"},
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 9},
                    "COMPONENTS": components,
                    "NODE_ELEMS": {"KEYS": keys},
                    "LOAD_CASE_NAMES": qualified}
        if parts:
            argument["PARTS"] = ["Part I", "Part 1/4", "Part 2/4", "Part 3/4", "Part J"]
        tables.append(request(name, "POST", "/post/table", {"Argument": argument},
                              table=key))
    return tables


def build_full_plan(bridge, design=None, extra_cases=None, combinations=None):
    """Return a plan that builds the bridge, loads it, solves it and reads back.

    The plan always starts with the empty document check and ends with the
    result tables, so it can be handed to the runner unchanged.

    The load part of the plan follows the order Civil needs: the static load
    cases, then the moving load code, the lanes and the moving load cases,
    then the load combinations. The combinations are written twice: once as
    general combinations, which the result tables read, and once as concrete
    design combinations, which the EN 1992 check reads.
    """
    design = design or {"standard": "EUROCODE", "load_cases": [], "combinations": []}
    plan = build_bridge_plan(bridge, design)
    # The load records have to be published after the model tables, which
    # build_bridge_plan has already appended.
    requests = plan["requests"]
    from .bridge_loads import load_tables
    from .midas_actions import combination_tables, moving_tables
    db, case_names, skipped = load_tables(bridge, plan["blockers"], plan["assumptions"])
    for table in ("STLD", "BODF", "BMLD", "CNLD", "ETMP", "SDSP"):
        if db.get(table):
            requests.append(request(table, "POST", "/db/" + table.lower(),
                                    {"Assign": db[table]}))
    plan["load_cases"] = case_names
    plan["skipped_loads"] = skipped
    for name in skipped:
        plan["assumptions"].append(f"荷载未写入：{name}")
    # The moving load part: the standard, the lanes and the cases.
    source_cases = list(bridge.get("load_cases", []))
    for extra in extra_cases or []:
        source_cases.append(extra)
    moving_db, moving_names, moving_notes = moving_tables(source_cases, bridge)
    for table in ("MVCD", "LLAN", "MVLDeu"):
        if moving_db.get(table):
            requests.append(request(table, "POST", "/db/" + table.lower(),
                                    {"Assign": moving_db[table]}))
    plan["moving_load_cases"] = moving_names
    for note in moving_notes:
        plan["assumptions"].append(f"移动荷载：{note}")
    # The combinations are built from the cases that were actually written,
    # so a combination never references a load the model does not carry.
    from .combinations import build_combinations
    by_name = {c.get("name"): c for c in source_cases}
    classified = []
    for name in case_names:
        case = dict(by_name.get(name, {"name": name, "kind": "permanent", "action": ""}))
        case["name"] = name
        classified.append(case)
    for name in moving_names:
        case = dict(by_name.get(name, {"name": name, "kind": "variable", "action": ""}))
        case["name"] = name
        case["analysis"] = "MV"
        classified.append(case)
    combos = combinations or build_combinations(classified)
    plan["combinations"] = combos
    general, concrete = combination_tables(combos)
    if general:
        requests.append(request("LCOM-GEN", "POST", "/db/lcom-gen",
                                {"Assign": general}))
    if concrete:
        requests.append(request("LCOM-CONC", "POST", "/db/lcom-conc",
                                {"Assign": concrete}))
    requests.append(request("保存模型与工况", "POST", "/doc/save", {}))
    requests.append(request("运行 Civil 分析", "POST", "/doc/anal", {}))
    element_ids = [e["id"] for e in bridge.get("elements", [])]
    node_ids = [n["id"] for n in bridge.get("nodes", [])]
    support_nodes = [s["node"] for s in bridge.get("supports", []) if s.get("node")]
    requested = [(name, "ST") for name in case_names]
    requested.extend((name, "MV") for name in moving_names)
    requests.extend(result_tables(element_ids, node_ids, support_nodes, requested))
    return plan
