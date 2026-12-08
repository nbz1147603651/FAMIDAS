"""Translate engineering load cases to Civil NX's numbered database records."""

import math

from .solver.midas_actions import SERVICE_TYPES, combination


def number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} 必须是有限数值")
    return value


def add_item(table, key, item):
    items = table.setdefault(str(key), {"ITEMS": []})["ITEMS"]
    items.append({"ID": len(items) + 1, **item})


def _target_ids(case, elements):
    ids = case.get("elements", list(elements))
    if "start_m" in case or "end_m" in case:
        if "elements" in case or not all(k in case for k in ("start_m", "end_m")):
            raise ValueError("作用范围需单独提供成对的起终里程或单元号")
        a, b = number(case["start_m"], "起点"), number(case["end_m"], "终点")
        ids = [i for i,e in elements.items() if a-1e-8 <= e["start_m"] and e["end_m"] <= b+1e-8]
        if (not ids or a >= b or abs(elements[ids[0]]["start_m"]-a) > 1e-8
                or abs(elements[ids[-1]]["end_m"]-b) > 1e-8):
            raise ValueError("作用范围端点必须落在网格节点")
    if not isinstance(ids, list) or not ids or len(set(ids)) != len(ids):
        raise ValueError("荷载作用单元须为非空、无重复的单元号列表")
    if any(i not in elements for i in ids):
        raise ValueError("荷载作用范围含未建模单元")
    return ids


def _lm1(case, db, elements):
    """EN 1991-2:2003 standard LM1, lane element distribution, explicit NA factors."""
    lanes = case.get("lanes")
    if case.get("model") != "LM1" or not lanes:
        raise ValueError("EUROCODE 移动工况需要 LM1 模型、车道宽度、偏心与单元路径")
    vehicle = case.get("vehicle", {})
    factors = {}
    for field, key, size in (("alpha_Q", "TANDEM_ADJUST_VALUES", 3),
                             ("alpha_q", "UDL_ADJUST_VALUES", 4),
                             ("amplification", "AMP_VALUES", 2)):
        values = vehicle.get(field)
        if not isinstance(values, list) or len(values) != size:
            raise ValueError(f"LM1 需要 {size} 个 {field} 项目参数")
        if any(number(v, field) < 0 for v in values):
            raise ValueError(f"LM1 {field} 不能为负")
        factors[key] = values
    lane_names = []
    for lane in lanes:
        lane_name = lane["name"]
        if lane_name in lane_names:
            raise ValueError("车道名称重复")
        lane_names.append(lane_name)
        if not ("elements" in lane or "start_m" in lane):
            raise ValueError("每条车道须指定有序单元路径或起终里程")
        ids = _target_ids(lane, elements)
        if any(elements[i]["j"] != elements[j]["i"] for i, j in zip(ids, ids[1:])):
            raise ValueError("车道单元在 i 至 j 方向未连续")
        width = number(lane["width_m"], "车道宽度")
        wheel = number(lane["wheel_spacing_m"], "轮距")
        if not 0 < wheel <= width:
            raise ValueError("车道宽度或轮距无效")
        record = {"COMMON": {"LL_NAME": lane_name, "LOAD_DIST": "LANE", "MOVING": "BOTH",
                             "WHEEL_SPACE": wheel, "WIDTH": width, "OPT_AUTO_LANE": False},
                  "LANE_ITEMS": [{"ELEM": i, "ECC": number(lane["eccentricity_m"], "车道偏心"),
                                  "ECCEN_VERT_LOAD": number(lane["vertical_eccentricity_m"], "竖向偏心")}
                                 for i in ids]}
        existing = next((v for v in db["LLAN"].values() if v["COMMON"]["LL_NAME"] == lane_name), None)
        if existing and existing != record:
            raise ValueError("同名车道的参数不一致")
        if not existing:
            db["LLAN"][str(len(db["LLAN"]) + 1)] = record
    representatives = {"characteristic": [1,1]}
    if case.get("action") == "traffic_lm1":
        for flavor in ("accompanying", "frequent"):
            values = case.get("representative_factors", {}).get(flavor, [0.75, 0.4])
            if not isinstance(values, list) or len(values) != 2 or any(not 0 <= number(v, flavor) <= 1 for v in values):
                raise ValueError("LM1 的代表值须分别指定 TS 和 UDL 两个 0–1 系数")
            representatives[flavor] = values
    aliases = {}
    for flavor, (ts, udl) in representatives.items():
        name = case["name"] + {"characteristic": "", "accompanying": "_A", "frequent": "_F"}[flavor]
        vehicle_name = name + "-LM1"
        key = str(len(db["MVHL"]) + 1)
        vehicle_params = {**factors,
                          "TANDEM_ADJUST_VALUES": [ts*v for v in factors["TANDEM_ADJUST_VALUES"]],
                          "UDL_ADJUST_VALUES": [udl*v for v in factors["UDL_ADJUST_VALUES"]]}
        db["MVHL"][key] = {"MVLD_CODE": 1, "VEHICLE_LOAD_NAME": vehicle_name,
                           "VEHICLE_LOAD_NUM": 1, "VEHICLE_TYPE_NAME": "Load Model 1",
                           "VEH_EUROCODE": {"SUB_TYPE": 1, **vehicle_params}}
        db["MVLDeu"][key] = {"LCNAME": name, "TYPE_LOADMODEL": 1, "VHLNAME1": vehicle_name,
                             "SLN_LIST": lane_names, "OPT_AUTO_OPTIMIZE": False, "OPT_LEADING": True}
        aliases[flavor] = name
    return aliases


def load_tables(model, design, blockers):
    db = {key: {} for key in ("STLD", "BODF", "BMLD", "CNLD", "ETMP", "MVCD", "LLAN", "MVHL",
                               "MVLDeu", "LCOM-GEN", "LCOM-CONC")}
    elements = {e["id"]: e for e in model.get("elements", [])}
    cases = {}
    combinations, representatives = {}, {}
    codes = {"EUROCODE": "EUROCODE", "EUROCODES": "EUROCODE",
             "AASHTO": "AASHTO LRFD", "CHINA": "CHINA"}
    code = str(design.get("standard", "EUROCODE")).upper()
    if code in codes:
        db["MVCD"]["1"] = {"CODE": codes[code]}
    else:
        blockers.append(f"尚未支持的 MIDAS 荷载规范 {code}")
    for index, case in enumerate(design.get("load_cases", []), 1):
        name = case.get("name", "")
        try:
            if not name or name in cases:
                raise ValueError("工况名称为空或重复")
            analysis = case.get("analysis", "ST")
            cases[name] = analysis
            kind = case["type"]
            if analysis == "MV" and code in ("EUROCODE", "EUROCODES") and kind == "moving":
                representatives[name] = _lm1(case, db, elements)
                continue
            if analysis != "ST":
                raise ValueError(f"不能转换 {analysis} 类型的工况")
            entry_type = case.get("midas_type") or {"self_weight": "D", "temperature": "T",
                                                     "prestress": "PS"}.get(kind, "USER")
            db["STLD"][str(index)] = {"NAME": name, "TYPE": entry_type}
            if kind == "self_weight":
                if any(field in case for field in ("elements", "start_m", "end_m", "station_m")):
                    raise ValueError("BODF 为全模型自重，不能用于局部区段")
                db["BODF"][str(index)] = {"LCNAME": name, "FV": [0, 0, number(case.get("value", -1), name)]}
            elif kind == "point":
                node = case.get("node")
                if node is None and "station_m" in case:
                    targets = [n["id"] for n in model["nodes"]
                               if abs(n.get("station_m", n["x"]) - case["station_m"]) < 1e-8]
                    if len(targets) == 1:
                        node = targets[0]
                if node not in {n["id"] for n in model["nodes"]}:
                    raise ValueError("集中作用需要唯一的节点或里程")
                direction = case.get("direction", "FZ")
                if direction not in {"FX","FY","FZ","MX","MY","MZ"}:
                    raise ValueError("集中作用方向无效")
                add_item(db["CNLD"], node, {"LCNAME": name, direction: number(case["value"], name)})
            elif kind == "uniform":
                value = number(case["value"], name)
                direction = case.get("direction", "GZ")
                if direction not in {"GX", "GY", "GZ", "LX", "LY", "LZ"}:
                    raise ValueError("荷载方向无效")
                for elem in _target_ids(case, elements):
                    add_item(db["BMLD"], elem, {"LCNAME": name, "CMD": "BEAM", "TYPE": "UNILOAD",
                             "DIRECTION": direction, "D": [0, 1, 0, 0], "P": [value, value, 0, 0],
                             "USE_PROJECTION": False, "USE_ECCEN": False})
            elif kind == "temperature":
                if any("alpha_per_C" not in m for m in model.get("materials", [])):
                    raise ValueError("温度工况需要各材料的线膨胀系数 alpha_per_C")
                for elem in _target_ids(case, elements):
                    add_item(db["ETMP"], elem, {"LCNAME": name, "TEMP": number(case["value"], name)})
            elif kind == "prestress":
                stress_cases = {item["LCNAME"] for t in model.get("tendons", [])
                                for item in t.get("midas", {}).get("prestress", {}).get("ITEMS", [])}
                if name not in stress_cases:
                    raise ValueError("没有对应的钢束张拉数据")
            else:
                raise ValueError(f"尚未适配荷载类型 {kind}")
        except (ValueError, KeyError, TypeError) as exc:
            blockers.append(f"荷载 {name} 无法写入 MIDAS，{exc}")
    for index, combo in enumerate(design.get("combinations", []), 1):
        name = combo.get("name", "")
        try:
            if not name or name in combinations or name in cases:
                raise ValueError("组合名称为空或重名")
            terms = []
            for term in combo["terms"]:
                analysis = term.get("analysis", "ST")
                if cases.get(term["case"]) != analysis:
                    raise ValueError(f"引用工况缺失或分析类型不同 {term['case']}")
                representation = term.get("representation", "characteristic")
                target_name = representatives.get(term["case"], {"characteristic": term["case"]})[representation]
                terms.append({"LCNAME": target_name, "ANAL": analysis,
                              "FACTOR": number(term["factor"], name)})
            if not terms:
                raise ValueError("没有组合分项")
            family = str(combo.get("family", ""))
            active = "SERVICE" if family.startswith("SLS") else "STRENGTH"
            service = SERVICE_TYPES.get(family, 0)
            record = combination(name, terms, kind="GEN", active=active,
                                 service_type=service, description=family)
            db["LCOM-GEN"][str(index)] = record
            # The concrete design table is what the EN 1992 check reads; the
            # general table is what the result tables read. Both carry the
            # same terms, so the two can never disagree.
            db["LCOM-CONC"][str(index)] = combination(
                name, terms, kind="CONC", active=active, service_type=service,
                description=family)
            combinations[name] = "CB:all" if any(t["ANAL"] == "MV" for t in terms) else "CB"
        except (ValueError, KeyError, TypeError) as exc:
            blockers.append(f"组合 {name} 无法写入 MIDAS，{exc}")
    if not cases or not combinations:
        blockers.append("缺少可求解的荷载工况或组合")
    return db, cases, combinations
