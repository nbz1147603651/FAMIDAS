"""Compile traceable Civil NX Open API requests from the domain model.

The local midas-api/pages manuals document each operation. LLAN's Eurocode
layout follows MIDAS Support, Traffic Line Lanes (article 35955170613273).
"""

from collections import defaultdict

from .midas_io import MidasClient, MidasError, probe_connection, run_plan
from .midas_loads import add_item, load_tables, number
from .midas_geometry import geometry_sections, member_selection, native_strip_sections, _polygon
from .geometry import polygon_properties


def _material(m):
    if "midas" in m:
        return m["midas"]
    kinds = {"concrete": "CONC", "steel": "STEEL", "user": "USER"}
    mat_type = kinds.get(m.get("type", "user"))
    if not mat_type:
        raise ValueError("未知材料类型")
    param = {"P_TYPE": 2, "ELAST": number(m["e_kN_m2"], "弹性模量"),
             "DEN": number(m["weight_kN_m3"], "容重"), "POISN": number(m["poisson"], "泊松比")}
    if param["ELAST"] <= 0 or param["DEN"] <= 0 or not -1 < param["POISN"] < 0.5:
        raise ValueError("弹性模量、容重或泊松比超出适用范围")
    if "alpha_per_C" in m:
        param["THERMAL"] = number(m["alpha_per_C"], "线膨胀系数")
    return {"TYPE": mat_type, "NAME": m["name"], "bMASS_DENS": False, "PARAM": [param]}


def _section(s):
    if "midas" in s:
        return s["midas"]
    if s["type"] not in ("rectangle", "rectangular"):
        raise ValueError("此截面需要经核对的 Civil SECT 记录（含几何、偏心及刚度）")
    height, width = number(s["height_m"], "截面高"), number(s["width_m"], "截面宽")
    if min(width, height) <= 0:
        raise ValueError("截面尺寸必须为正")
    return {"SECTTYPE": "DBUSER", "SECT_NAME": s["name"],
            "SECT_BEFORE": {"OFFSET_PT": "CC", "OFFSET_CENTER": 0, "USER_OFFSET_REF": 0,
                            "HORZ_OFFSET_OPT": 0, "VERT_OFFSET_OPT": 0, "DATATYPE": 2,
                            "SHAPE": "SB", "USE_SHEAR_DEFORM": True, "USE_WARPING_EFFECT": False,
                            "SECT_I": {"vSIZE": [height, width] + [0] * 8}}}


def _stiffness(values):
    if len(values) != 6 or any(number(v, "刚度分量") < 0 for v in values):
        raise ValueError("需提供六个非负刚度分量")
    return list(values)


def _model_db(model, blockers, geometry_only=False):
    db = defaultdict(dict)
    db["UNIT"]["1"] = {"FORCE": "KN", "DIST": "M", "HEAT": "KJ", "TEMPER": "C"}
    for group, table, convert in (("materials", "MATL", _material), ("sections", "SECT", _section)):
        for item in model.get(group, []):
            try:
                db[table][str(item["id"])] = convert(item)
            except (KeyError, TypeError, ValueError) as exc:
                blockers.append(f"{item.get('name', table)} 缺少可用的 {table} 数据，{exc}")
    if not db["MATL"] or not db["SECT"]:
        blockers.append("模型缺少可发布的截面或材料")
    for n in model.get("nodes", []):
        db["NODE"][str(n["id"])] = {a.upper(): number(n[a], "节点坐标") for a in ("x", "y", "z")}
    for e in model.get("elements", []):
        if str(e["section"]) not in db["SECT"] or str(e["material"]) not in db["MATL"]:
            blockers.append("存在引用未发布材料或截面的梁单元")
        if not all(str(e[a]) in db["NODE"] for a in ("i", "j")) or e["i"] == e["j"]:
            blockers.append("存在端节点丢失或重合的梁单元")
        db["ELEM"][str(e["id"])] = {"TYPE": "BEAM", "NODE": [e["i"], e["j"]] + [0] * 6,
                                    "MATL": e["material"], "SECT": e["section"],
                                    "ANGLE": number(e.get("angle_deg", 0), "单元转角")}
    if not db["NODE"] or not db["ELEM"]:
        blockers.append("缺少有限元节点或单元")
    if geometry_only:
        return db
    for support in model.get("supports", []):
        if "restraint" not in support or not support.get("node"):
            blockers.append("存在未转换为六自由度边界的源支座")
            continue
        node = support["node"]
        if str(node) not in db["NODE"]:
            blockers.append(f"支座节点 {node} 不在模型中")
            continue
        pattern = support["restraint"]
        if len(pattern) != 6 or any(x not in "01" for x in pattern):
            raise ValueError("支座约束须指定六个平动和转动自由度")
        if "1" in pattern:
            add_item(db["CONS"], node, {"CONSTRAINT": pattern + "0"})
        values = _stiffness(support.get("spring", [0] * 6))
        if any(values):
            if any(v and flag == "1" for v, flag in zip(values, pattern)):
                blockers.append(f"支座节点 {node} 的刚性约束与弹簧作用在同一自由度")
            add_item(db["NSPR"], node, {"TYPE": "LINEAR", "F_S": [False] * 6, "SDR": values,
                                       "FormType": 0, "DAMPING": False})
    if not db["CONS"] and not db["NSPR"]:
        blockers.append("缺少支承边界条件")
    for link in model.get("connections", []):
        if "i" not in link or "j" not in link:
            blockers.append("存在未映射端节点或施工阶段的源连接")
            continue
        i, j = link["i"], link["j"]
        if str(i) not in db["NODE"] or str(j) not in db["NODE"] or i == j:
            blockers.append(f"连接 {link['id']} 端节点无效")
        elif link["type"] == "rigid":
            add_item(db["RIGD"], i, {"DOF": 111111, "S_NODE": [j]})
        elif link["type"] == "elastic":
            db["ELNK"][str(link["id"])] = {"NODE": [i, j], "LINK": "GEN", "R_S": [False] * 6,
                                          "SDR": _stiffness(link["stiffness"]), "bSHEAR": False,
                                          "ANGLE": number(link.get("angle_deg", 0), "连接坐标转角")}
        else:
            blockers.append(f"未知的连接形式 {link['type']}")
    for t in model.get("tendons", []):
        raw = t.get("midas", {})
        if not all(raw.get(key) for key in ("property", "profile", "prestress")):
            blockers.append(f"钢束 {t.get('name', t.get('id'))} 缺少已核对的特性、形状或张拉记录")
            continue
        for key, table in (("property", "TDNT"), ("profile", "TDNA"), ("prestress", "TDPL")):
            db[table][str(t["id"])] = raw[key]
    return db


def _request(label, method, path, body=None, **extra):
    return dict(label=label, method=method, path=path, body=body, **extra)


def _outputs(model, cases, combos):
    case_names = [f"{n}({'MV:all' if a == 'MV' else a})" for n, a in cases.items()]
    case_names += [f"{n}({a})" for n, a in combos.items()]
    result = []
    for key, name, kind, keys, components in (
        ("beam_forces", "BeamForce", "BEAMFORCE", [e["id"] for e in model.get("elements", [])],
         ["Elem", "Load", "Part", "Axial", "Shear-y", "Shear-z", "Torsion", "Moment-y", "Moment-z"]),
        ("displacements", "Displacements", "DISPLACEMENTG", [n["id"] for n in model.get("nodes", [])],
         ["Node", "Load", "DX", "DY", "DZ", "RX", "RY", "RZ"]),
        ("reactions", "Reactions", "REACTIONG", sorted({s["node"] for s in model.get("supports", [])}),
         ["Node", "Load", "FX", "FY", "FZ", "MX", "MY", "MZ"]),
    ):
        argument = {"TABLE_NAME": name, "TABLE_TYPE": kind, "UNIT": {"FORCE": "kN", "DIST": "m"},
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 9}, "COMPONENTS": components,
                    "NODE_ELEMS": {"KEYS": keys}, "LOAD_CASE_NAMES": case_names}
        if key == "beam_forces":
            argument["PARTS"] = ["Part I", "Part 1/4", "Part 2/4", "Part 3/4", "Part J"]
        result.append(_request(name, "POST", "/post/table", {"Argument": argument}, table=key))
    if combos:
        name = next(iter(combos))
        for label, filename, comp, column in (("弯矩 My","moment.jpg","My","Moment-y"),
                                             ("剪力 Fz","shear.jpg","Fz","Shear-z")):
            spec = _capture(label, filename, name, comp)
            spec["envelope"] = {"column":column, "combinations":list(combos)}
            result.append(spec)
    return result


def _capture(title, filename, name=None, component=None):
    params = {"WIDTH": 1600, "HEIGHT": 900, "SET_MODE": "pre", "SET_HIDDEN": False,
              "ANGLE": {"HORIZONTAL": 35, "VERTICAL": 20}, "EXPORT_PATH": "{run_dir}/" + filename}
    if name:
        params.update(SET_MODE="post", RESULT_GRAPHIC={
            "CURRENT_MODE": "beam diagrams", "LOAD_CASE_COMB": {"TYPE": "CB", "NAME": name, "MINMAX": "max"},
            "COMPONENTS": {"PART": "total", "COMP": component}, "TYPE_OF_DISPLAY": {"LEGEND": {"OPT_CHECK": True}}})
    return _request(title, "POST", "/view/capture", {"Argument": params}, image=filename, case=name)


def _new_document():
    return [_request("核对空白文档", "GET", "/ope/projectstatus"),
            _request("新建 MIDAS 项目", "POST", "/doc/new", {}),
            _request("保存独立模型", "POST", "/doc/saveas", {"Argument": "{run_dir}/model.mcb"})]


def _section_check(sections):
    expected = {}
    for s in sections:
        expected[str(s["id"])] = {prop: s[field] for prop, field in (
            ("Area", "area_m2"), ("Iyy", "iy_m4"), ("Izz", "iz_m4")) if field in s}
    return _request("复核截面刚度", "GET", "/ope/sectprop", expected=expected)


def geometry_plan(project, model, member):
    blockers = []
    requests = _new_document()
    selected = member
    try:
        key, elements, nodes, materials = member_selection(project, model, member)
        selected = {"submodel": key[0], "member": key[1]}
        sections, elements = geometry_sections(project, model, elements)
        view = dict(materials=materials, nodes=nodes, elements=elements, sections=sections)
        db = _model_db(view, blockers, geometry_only=True)
        for table in ("UNIT", "MATL", "SECT", "NODE", "ELEM"):
            if db[table]:
                requests.append(_request(table, "PUT" if table == "UNIT" else "POST",
                                         "/db/" + table.lower(), {"Assign": db[table]}))
        requests.extend([_request("保存几何草模", "POST", "/doc/save", {}),
                         _section_check(sections), _capture("构件几何", "model.jpg")])
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        blockers.append(f"构件几何无法发布，{exc}")
    return {"mode": "geometry", "member": selected, "requests": requests, "blockers": blockers,
            "description": "以区段中点代表变截面。多边形带入毛截面面积和弯曲惯性矩；扭转、剪切、支承、钢束及阶段效应待分析建模。"}


def write_geometry(plan, output_dir, client=None):
    if plan.get("mode") != "geometry" or any(s["path"] in {"/doc/anal", "/post/table"} for s in plan["requests"]):
        raise MidasError("需要单构件几何草模清单")
    return run_plan(plan, output_dir, client)


def isolated_section_plan(section):
    """Write drawing profiles to an empty section database and measure them in Civil."""
    records = section if isinstance(section, list) else [section]
    requests = _new_document()
    blockers, sections, origins, db, measures, cache = [], [], [], {}, [], {}
    for index, s in enumerate(records, 1):
        try:
            g = {**polygon_properties(s["rings"]), "rings": s["rings"]}
            entry = {"SECTTYPE": "VALUE", "CALC_OPT": True, "SECT_NAME": f"S{index} {s['name']}",
                     "SECT_BEFORE": {"SHAPE": "GEN", "OFFSET_PT": "CC", "OFFSET_CENTER": 0,
                                     "USE_SHEAR_DEFORM": True, "SECT_I": _polygon(g)}}
            db[str(index)] = entry
            sections.append({"id":index, **g})
            origins.append({"id":index, "name":s["name"], "source":s.get("source"),
                            "area_m2":g["area_m2"], "iy_m4":g["iy_m4"], "iz_m4":g["iz_m4"]})
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            blockers.append(f"截面 {index} 几何无效，{exc}")
    if not records:
        blockers.append("至少需要一个截面")
    for s, g in zip(origins, sections):
        measures.append({**s, "samples":native_strip_sections(g, db, cache)})
    check = _section_check(sections)
    check["measurements"] = measures
    requests.extend([_request("UNIT","PUT","/db/unit",{"Assign":{"1":{"FORCE":"KN","DIST":"M","TEMPER":"C"}}}),
                     _request("绘图轮廓","POST","/db/sect",{"Assign":db}),
                     _request("保存截面库","POST","/doc/save",{}), check])
    return {"mode":"geometry", "requests":requests, "blockers":blockers, "sections":origins,
            "description":"独立截面计量库。原生矩形条带回读结合二点 Gauss 积分，独立重算闭合截面的面积、Iy、Iz。"}

def build_plan(project, model, design):
    """Preview exactly the ordered requests; placeholders resolve into a new run directory."""
    blockers = list(project.get("issues", [])) + list(model.get("issues", []))
    blockers.extend(design.get("errors", []))
    requests = _new_document()
    try:
        db = _model_db(model, blockers)
        load_db, cases, combinations = load_tables(model, design, blockers)
        source_names = {c.get("name") for c in project.get("load_cases", [])}
        if any(name not in cases for name in source_names):
            blockers.append("存在未转换为 Civil 工况的源荷载")
        db.update(load_db)
        for table in ("UNIT", "MATL", "SECT", "NODE", "ELEM", "RIGD", "ELNK", "CONS", "NSPR",
                      "STLD", "TDNT", "TDNA", "TDPL", "BODF", "BMLD", "CNLD", "ETMP", "MVCD", "LLAN",
                      "MVHL", "MVLDeu", "LCOM-GEN", "LCOM-CONC"):
            if db[table]:
                method = "PUT" if table in ("UNIT", "MVCD") else "POST"
                requests.append(_request(table, method, "/db/" + table.lower(), {"Assign": db[table]}))
        requests.extend([_request("保存模型与工况", "POST", "/doc/save", {}), _section_check(model.get("sections", [])),
                         _capture("有限元模型", "model.jpg"), _request("运行 Civil 分析", "POST", "/doc/anal", {})])
        requests.extend(_outputs(model, cases, combinations))
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        blockers.append(f"MIDAS 输入记录不完整，{exc}")
    return {"requests": requests, "blockers": list(dict.fromkeys(str(x) for x in blockers)),
            "units": {"force": "kN", "length": "m", "temperature": "°C"}}
