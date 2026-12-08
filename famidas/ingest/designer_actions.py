"""Read the action definitions that 方案设计师 keeps in `operation`.

The V4 export stores the variable actions of a submodel in the `operation`
block rather than in a load case list: the traffic model, the temperature
actions, the support settlements and the overturning checks. The static
actions of the construction stages are already read from `constructionList`.

Every action is returned with the fields the source actually carries, so a
conversion to another standard can be traced back to the original entry. The
source standard is JTG 2018, so a Eurocode conversion is a mapping and not a
identity: the traffic model in particular is not the same load model.
"""
from __future__ import annotations


def _number(value, default=None):
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def read_operation(operation, submodel):
    """Return the load cases described by one submodel's `operation` block."""
    cases = []
    if not isinstance(operation, dict):
        return cases
    general = operation.get("m_General") or {}
    # System temperature: the source gives the rise and the fall separately.
    rise = _number(general.get("m_dIncreTemp"))
    fall = _number(general.get("m_dDecreTemp"))
    if rise:
        cases.append({"name": f"系统升温-{submodel}", "kind": "variable",
                      "action": "temperature", "type": "temperature",
                      "analysis": "ST", "value": rise,
                      "source": "operation.m_General.m_dIncreTemp",
                      "source_standard": "JTG 2018"})
    if fall:
        cases.append({"name": f"系统降温-{submodel}", "kind": "variable",
                      "action": "temperature", "type": "temperature",
                      "analysis": "ST", "value": -fall,
                      "source": "operation.m_General.m_dDecreTemp",
                      "source_standard": "JTG 2018"})
    for entry in operation.get("m_vecGradientTemperature") or []:
        name = entry.get("name") or f"梯度温度-{submodel}"
        cases.append({"name": name, "kind": "variable", "action": "temperature",
                      "type": "gradient_temperature", "analysis": "ST",
                      "component": entry.get("component"),
                      "mode": entry.get("temMode"),
                      "source": "operation.m_vecGradientTemperature",
                      "source_standard": "JTG 2018"})
    for entry in operation.get("m_vecForcedDisplace") or []:
        name = entry.get("name") or f"支座沉降-{submodel}"
        cases.append({"name": name, "kind": "permanent", "action": "settlement",
                      "type": "settlement", "analysis": "ST",
                      "support": entry.get("support"),
                      "displacement": {axis: _number(entry.get(axis), 0.0)
                                       for axis in ("dx", "dy", "dz", "rx", "ry", "rz")},
                      "source": "operation.m_vecForcedDisplace",
                      "source_standard": "JTG 2018"})
    for entry in operation.get("m_vecZxLiveLoad") or []:
        name = entry.get("name") or f"汽车荷载-{submodel}"
        # The source traffic model is the Chinese highway class, not the
        # Eurocode load model. It is recorded under its own action name so
        # that a conversion to LM1 has to be made explicitly.
        cases.append({"name": name, "kind": "variable", "action": "traffic_jtg",
                      "type": "moving", "analysis": "MV",
                      "span": _number(entry.get("span")),
                      "driving_line": entry.get("drivingLine"),
                      "impact_factor": _number(entry.get("impactFactorP")),
                      "sidewalk_width": _number(entry.get("sidewalkWidth")),
                      "envelopes": entry.get("m_envelopes"),
                      "source": "operation.m_vecZxLiveLoad",
                      "source_standard": "JTG 2018",
                      "note": "源模型为公路-I 级车辆荷载，转换为欧标 LM1 时须重新"
                              "定义车道、轴组与均布荷载，不能直接沿用原值。"})
    for entry in operation.get("m_vecHxLiveLoad") or []:
        name = entry.get("name") or f"横向荷载-{submodel}"
        cases.append({"name": name, "kind": "variable", "action": "traffic",
                      "type": "moving", "analysis": "MV",
                      "source": "operation.m_vecHxLiveLoad",
                      "source_standard": "JTG 2018"})
    for entry in operation.get("m_vecConcurrentReaction") or []:
        name = entry.get("name") or f"并发力-{submodel}"
        cases.append({"name": name, "kind": "variable", "action": "traffic",
                      "type": "concurrent", "analysis": "ST",
                      "source": "operation.m_vecConcurrentReaction",
                      "source_standard": "JTG 2018"})
    for entry in operation.get("m_data_prevent_oveturns") or []:
        name = entry.get("name") or f"抗倾覆-{submodel}"
        cases.append({"name": name, "kind": "variable", "action": "traffic",
                      "type": "overturning", "analysis": "ST",
                      "source": "operation.m_data_prevent_oveturns",
                      "source_standard": "JTG 2018"})
    # The construction stages carry the permanent and prestress actions.
    return cases


def _resolve_position(reference, members):
    """Resolve a position reference to a node number.

    The designer names a position by the component it belongs to and the
    label of the node inside that component, which is what the finite element
    model needs as a number.
    """
    if not isinstance(reference, dict):
        return None
    component = reference.get("m_component") or reference.get("component")
    label = reference.get("m_node") or reference.get("node")
    ids = members.get(component, ({}, {}, {}))[0] or {}
    return ids.get(label)


def _offset(reference):
    if not isinstance(reference, dict):
        return [0.0, 0.0, 0.0]
    return [_number(reference.get(axis), 0.0) for axis in ("dX", "dY", "dZ")]


def read_stage_actions(stages, submodel, members=None):
    """Return the static actions defined inside the construction stages.

    The same action can appear in more than one stage, because a stage may
    repeat the load of an earlier one. Only the first occurrence is kept, and
    the stages that repeated it are recorded so the repetition stays visible.

    A linear load is described by its value at both ends and by the nodes it
    runs between; the nodes are resolved here so the finite element model
    receives numbers rather than labels.
    """
    members = members or {}
    cases = []
    seen = {}
    for stage in stages or []:
        if stage.get("submodel") != submodel:
            continue
        name = stage.get("name", "")
        definition = stage.get("definition", {}) or {}
        for key, kind, action in (
                ("m_data_linear_load", "permanent", "superimposed_dead"),
                ("m_data_concentrated_load", "permanent", "superimposed_dead")):
            for entry in definition.get(key, []) or []:
                label = entry.get("name") or key
                full = f"{name}-{label}"
                if full in seen:
                    seen[full]["repeated_in"].append(name)
                    continue
                record = {"name": full, "kind": kind, "action": action,
                          "type": "uniform" if key.endswith("linear_load") else "point",
                          "analysis": "ST", "stage": name, "definition": entry,
                          "repeated_in": [],
                          "source": f"constructionList.{key}",
                          "source_standard": "JTG 2018"}
                if key.endswith("linear_load"):
                    record["direction"] = {"Fz": "GZ", "Fy": "GY", "Fx": "GX"}.get(
                        entry.get("direction"), "GZ")
                    record["start_load"] = _number(entry.get("startLoad"), 0.0)
                    record["end_load"] = _number(entry.get("endLoad"), 0.0)
                    record["start_node"] = _resolve_position(entry.get("startPos"), members)
                    record["end_node"] = _resolve_position(entry.get("endPos"), members)
                    record["start_offset"] = _offset(entry.get("startPos"))
                    record["end_offset"] = _offset(entry.get("endPos"))
                else:
                    record["direction"] = {"Fz": "FZ", "Fy": "FY", "Fx": "FX"}.get(
                        entry.get("direction"), "FZ")
                    record["value"] = _number(entry.get("load") or entry.get("value"), 0.0)
                    record["node"] = _resolve_position(entry.get("pos") or
                                                       entry.get("node"), members)
                seen[full] = record
                cases.append(record)
        for entry in definition.get("m_data_tendon_install_uninstall", []) or []:
            label = entry.get("name") or "钢束张拉"
            full = f"{name}-{label}"
            if full in seen:
                seen[full]["repeated_in"].append(name)
                continue
            record = {"name": full, "kind": "prestress", "action": "prestress",
                      "type": "prestress", "analysis": "ST",
                      "stage": name, "definition": entry, "repeated_in": [],
                      "option": entry.get("option"),
                      "source": "constructionList.m_data_tendon_install_uninstall",
                      "source_standard": "JTG 2018"}
            seen[full] = record
            cases.append(record)
        for entry in definition.get("m_data_gradient_temperature", []) or []:
            label = entry.get("name") or "梯度温度"
            full = f"{name}-{label}"
            if full in seen:
                seen[full]["repeated_in"].append(name)
                continue
            record = {"name": full, "kind": "variable", "action": "temperature",
                      "type": "gradient_temperature", "analysis": "ST",
                      "stage": name, "definition": entry, "repeated_in": [],
                      "source": "constructionList.m_data_gradient_temperature",
                      "source_standard": "JTG 2018"}
            seen[full] = record
            cases.append(record)
    return cases


def deduplicate(cases):
    """Drop repeated names, keeping the first and recording the duplicates.

    A name collision makes the combination engine refuse the whole project,
    so the repeated entries are folded into the one that survives.
    """
    seen = {}
    unique = []
    for case in cases:
        name = case.get("name")
        if name in seen:
            seen[name].setdefault("duplicates", []).append(case.get("source", ""))
            continue
        case.setdefault("duplicates", [])
        seen[name] = case
        unique.append(case)
    return unique
