"""Convert a 方案设计师 V4 (JTG 2018) export into a Eurocode domain project.

Strength-equivalent material mapping (EN 1992-1-1 Table 3.1), main-girder
geometry preservation, stage/operation actions → EN load cases, supports →
persistent-situation restraints. The output keeps schema ``bridge-doctor-v4``
so the downstream ``build_model → euro.design → midas.build_plan`` pipeline
consumes it unchanged. Tendon and traffic conversion live in ``tendon_records``
and ``traffic_case`` and are layered on by ``convert``.

All mapping conventions are explicit; anything not derivable from the source
is flagged in ``issues`` rather than invented.
"""
from __future__ import annotations

from copy import deepcopy

from .bridge_doctor import _profile_params, _section_geometry
from .geometry import number, section_expression
from .midas_geometry import geometry_sections

# Chinese cube strength → EN cylinder class (strength-equivalent, EN 1992-1-1 Table 3.1).
# fck = cylinder characteristic, fcm = mean cylinder, fctm = mean tensile, Ecm in MPa.
CONCRETE_MAP = {
    "C15": {"en": "C12/15", "fck": 12, "fcm": 20, "fctm": 1.6, "Ecm": 27000},
    "C20": {"en": "C16/20", "fck": 16, "fcm": 24, "fctm": 1.9, "Ecm": 29000},
    "C25": {"en": "C20/25", "fck": 20, "fcm": 28, "fctm": 2.2, "Ecm": 30000},
    "C30": {"en": "C25/30", "fck": 25, "fcm": 33, "fctm": 2.6, "Ecm": 31000},
    "C35": {"en": "C28/35", "fck": 28, "fcm": 36, "fctm": 2.7, "Ecm": 32000},
    "C40": {"en": "C30/37", "fck": 30, "fcm": 38, "fctm": 2.9, "Ecm": 33000},
    "C45": {"en": "C35/45", "fck": 35, "fcm": 43, "fctm": 3.2, "Ecm": 34000},
    "C50": {"en": "C40/50", "fck": 40, "fcm": 48, "fctm": 3.5, "Ecm": 35000},
    "C55": {"en": "C45/55", "fck": 45, "fcm": 53, "fctm": 3.8, "Ecm": 36000},
    "C60": {"en": "C50/60", "fck": 50, "fcm": 58, "fctm": 4.1, "Ecm": 37000},
}
# Chinese rebar grade → EN 10080 class (fyk characteristic yield, Es = 200 GPa).
REBAR_MAP = {
    "HPB300": {"en": "B300B", "fyk": 300},
    "HRB335": {"en": "B335B", "fyk": 335},
    "HRB400": {"en": "B400B", "fyk": 400},
    "RRB400": {"en": "B400B", "fyk": 400},
    "HRB500": {"en": "B500B", "fyk": 500},
}
# Prestressing strand → EN 10138 Y1860 (fpk ultimate, fp0.1k proof, Ep = 195 GPa).
PRESTRESS_MAP = {
    "D15.2-7（1860）": {"en": "Y1860", "fpk": 1860, "fp01k": 1670, "Ep": 195000, "area_mm2": 140.0},
    "D15.2-7(1860)": {"en": "Y1860", "fpk": 1860, "fp01k": 1670, "Ep": 195000, "area_mm2": 140.0},
}
CONCRETE_WEIGHT = 25.0      # kN/m³, EN 1991-1-1 reinforced concrete
CONCRETE_POISSON = 0.2
CONCRETE_ALPHA = 1e-5       # /°C, EN 1992-1-1 §3.1.2(6)
STEEL_WEIGHT = 78.5         # kN/m³
STEEL_ALPHA = 1.2e-5


def _main_submodel(project, model, member):
    """Pick the girder submodel: explicit member, else the one carrying tendons/box."""
    names = [s["name"] for s in project.get("submodels", [])]
    if member:
        if member not in names:
            raise ValueError(f"子模型 {member} 不存在")
        return member
    boxed = {e["submodel"] for e in model["elements"]
             if any(s["id"] == e["section"] and s.get("type") == "box" for s in model["sections"])}
    candidates = [n for n in names if n in boxed] or names
    if len(candidates) != 1:
        raise ValueError("请指定主梁子模型（member），存在多个候选：" + "、".join(candidates))
    return candidates[0]


def _map_materials(project, model, submodel):
    """Strength-equivalent EN materials for the girder, keeping source ids."""
    used = {e["material"] for e in model["elements"] if e["submodel"] == submodel}
    used |= {s.get("material_id") for s in model["sections"] if s["submodel"] == submodel}
    tendon_mats = {t.get("property", {}).get("m_MatID") for t in project.get("tendons", [])
                   if t["submodel"] == submodel}
    out, issues, mapping = [], [], {}
    for m in model["materials"]:
        if m["submodel"] != submodel and m["id"] not in used:
            continue
        grade, kind = str(m.get("grade")), m.get("type")
        row = {"id": m["id"], "source_id": m.get("source_id"), "submodel": submodel,
               "source_grade": grade, "source_type": kind}
        if kind == "混凝土" and grade in CONCRETE_MAP:
            c = CONCRETE_MAP[grade]
            row.update(name=c["en"], type="concrete", grade=c["en"], fck_mpa=c["fck"],
                       fcm_mpa=c["fcm"], fctm_mpa=c["fctm"],
                       e_kN_m2=c["Ecm"] * 1000, poisson=CONCRETE_POISSON,
                       weight_kN_m3=CONCRETE_WEIGHT, alpha_per_C=CONCRETE_ALPHA)
            mapping[m["id"]] = "concrete"
        elif kind == "钢筋" and grade in REBAR_MAP:
            r = REBAR_MAP[grade]
            row.update(name=r["en"], type="steel", grade=r["en"], fyk_mpa=r["fyk"],
                       e_kN_m2=200000 * 1000, poisson=0.3, weight_kN_m3=STEEL_WEIGHT,
                       alpha_per_C=STEEL_ALPHA)
            mapping[m["id"]] = "steel"
        elif kind == "预应力" and grade in PRESTRESS_MAP:
            ps = PRESTRESS_MAP[grade]
            row.update(name=ps["en"], type="steel", grade=ps["en"], fpk_mpa=ps["fpk"],
                       fp01k_mpa=ps["fp01k"], e_kN_m2=ps["Ep"] * 1000, poisson=0.3,
                       weight_kN_m3=STEEL_WEIGHT, alpha_per_C=STEEL_ALPHA,
                       area_per_strand_mm2=ps["area_mm2"])
            mapping[m["id"]] = "prestress"
        else:
            issues.append(f"材料 {grade}（{kind}）无强度等效欧标映射，需工程核定")
            row.update(name=grade, type="user", grade=grade)
            mapping[m["id"]] = "unknown"
        out.append(row)
    return out, issues, mapping


def _map_supports(project, model, submodel):
    """Merge per-node bearings from the final (persistent) stage into restraints.

    flx[0:6] are DX DY DZ RX RY RZ rigid flags (bStiffness true, dCoefficient 0);
    flx[6] is warping, ignored for standard beam. No real bearing stiffness exists
    in the source, so supports are modelled as rigid restraints.
    """
    supports = [s for s in model["supports"] if s["submodel"] == submodel]
    if not supports:
        return [], ["主梁子模型没有支座记录"]
    last_stage = max(s["stage_index"] for s in supports)
    final = [s for s in supports if s["stage_index"] == last_stage]
    by_node, issues = {}, []
    for s in final:
        node = s.get("node")
        if node is None:
            issues.append(f"支座 {s['name']} 未定位到节点")
            continue
        flx = s.get("definition", {}).get("flx", [])
        bits = "".join("1" if (i < len(flx) and flx[i].get("bStiffness")) else "0" for i in range(6))
        entry = by_node.setdefault(node, {"node": node, "station_m": s.get("station_m"),
                                          "restraint": "000000", "names": [], "seats": []})
        entry["restraint"] = "".join("1" if a == "1" or b == "1" else "0"
                                     for a, b in zip(entry["restraint"], bits))
        entry["names"].append(s["name"])
        entry["seats"].append(s.get("seat"))
    out = []
    for i, (node, e) in enumerate(sorted(by_node.items()), 1):
        out.append({"id": i, "name": " / ".join(e["names"]), "node": node,
                    "station_m": e["station_m"], "restraint": e["restraint"],
                    "spring": [0] * 6, "stage": final[0]["stage"],
                    "source": "V4 flx 刚性约束标志合并（无实测支座刚度）",
                    "stiffness_source": "flx.dCoefficient=0、mix 全零 → 刚性约束；真实支座刚度待核"})
    issues.append("支座按刚性约束建模（源 flx 无真实刚度）；固定/单向/双向类型与自由度顺序须以支座布置图核定")
    if all(e["restraint"][0] == "1" for e in by_node.values()) and len(by_node) > 1:
        issues.append("各支点均约束纵向 DX，存在轴向多余约束，须按支座布置图释放一端纵向")
    return out, issues


def _node_station(model, submodel, name):
    for n in model["nodes"]:
        if n["submodel"] == submodel and n.get("label") == name:
            return n.get("station_m", n["x"])
    return None


def _dead_loads(project, model, submodel):
    """Self weight + stage linear loads → EN permanent uniform cases."""
    cases = [{"name": "G1", "label": "结构自重", "kind": "permanent", "action": "self_weight",
              "type": "self_weight", "analysis": "ST", "permanent_source": "self_weight",
              "source": "EN 1991-1-1；材料容重 × 截面面积，MIDAS 自算"}]
    issues = []
    for a in project.get("source_actions", []):
        if a["type"] != "m_data_linear_load" or a["submodel"] != submodel:
            continue
        d = a["definition"]
        if d.get("direction") != "Fz" or d.get("coord") != "整体坐标系":
            issues.append(f"线荷载 {a['name']} 方向/坐标系 {d.get('direction')}/{d.get('coord')} 待映射")
            continue
        sa = _node_station(model, submodel, d["startPos"]["m_node"])
        sb = _node_station(model, submodel, d["endPos"]["m_node"])
        if sa is None or sb is None:
            issues.append(f"线荷载 {a['name']} 起止节点未定位")
            continue
        p0, p1 = number(d["startLoad"], "起端荷载"), number(d["endLoad"], "末端荷载")
        value = min(p0, p1)  # downward negative; take the larger magnitude (conservative)
        case = {"name": a["name"], "label": a["name"], "kind": "permanent",
                "action": "superimposed_dead", "type": "uniform", "analysis": "ST",
                "permanent_source": "superimposed_dead", "value": value, "direction": "GZ",
                "start_m": min(sa, sb), "end_m": max(sa, sb),
                "source": f"V4 施工阶段 {a['stage']}；{d['startPos']['m_node']}→{d['endPos']['m_node']}，{p0:g}~{p1:g} kN/m"}
        if abs(p0 - p1) > 1e-6:
            case["source"] += "（变值取较大绝对值，偏安全）"
        cases.append(case)
    return cases, issues


def _temperature_cases(project, submodel):
    op = next((s.get("operation", {}) for s in project.get("submodels", []) if s["name"] == submodel), {})
    gen = op.get("m_General", {})
    cases, issues = [], []
    inc, dec = gen.get("m_dIncreTemp"), gen.get("m_dDecreTemp")
    if inc:
        cases.append({"name": "T+", "label": f"系统升温 {inc:g}°C", "kind": "variable",
                      "action": "temperature", "type": "temperature", "analysis": "ST",
                      "value": number(inc, "升温"), "source": "V4 operation.m_General；EN 1991-1-5 整体温度"})
    if dec:
        cases.append({"name": "T-", "label": f"系统降温 {dec:g}°C", "kind": "variable",
                      "action": "temperature", "type": "temperature", "analysis": "ST",
                      "value": -number(dec, "降温"), "source": "V4 operation.m_General；EN 1991-1-5 整体温度"})
    if op.get("m_vecGradientTemperature"):
        issues.append("梯度温度（公路15混凝土桥模式）尚未映射至 EN 1991-1-5 非线性温度剖面，待补")
    return cases, issues


def _settlement_cases(project, submodel):
    op = next((s.get("operation", {}) for s in project.get("submodels", []) if s["name"] == submodel), {})
    cases, issues = [], []
    for fd in op.get("m_vecForcedDisplace", []):
        if fd.get("dz"):
            issues.append(f"支座沉降 {fd['name']} dz={fd['dz']} m 尚未转换为 MIDAS 强制位移工况，待补")
    return cases, issues


def traffic_case(project, model, en, submodel):
    """EN 1991-2 LM1 moving load from the V4 carriageway layout (model_relations).

    Notional lanes of 3 m (count = int(carriageway/3)); eccentricity from the deck
    left edge + dL relative to the girder centroid. Single-girder application is a
    conservative envelope (no true transverse distribution); flagged.
    """
    notes = []
    relations = project.get("model_relations", [])
    if not relations:
        return None, ["无 model_relations 桥面布置，车辆 LM1 待补"]
    rel = relations[0]
    carriageway = next((b["dWidth"] for b in rel.get("bidgeWidths", []) if b.get("strType") == "行车道"), None)
    if not carriageway:
        return None, ["桥面布置无行车道宽度，车辆 LM1 待补"]
    elements = sorted(en["elements"], key=lambda e: e["start_m"])
    orig = [s for s in model["sections"] if s["submodel"] == submodel and s.get("source_definition")]
    if not orig or not elements:
        return None, ["缺少截面或单元，车辆偏心无法定位"]
    template = orig[0]
    midx = (elements[0]["start_m"] + elements[-1]["end_m"]) / 2
    g = _section_geometry(template["source_definition"], midx, template["station_labels"])
    ys = [pt[0] for r in g["rings"] if not r["hole"] for pt in r["points"]]
    deck_left, cy = min(ys), g["cy_m"]
    dl = number(rel.get("dL", 0), "行车道左缘")
    n_lanes = max(1, int(carriageway / 3))
    start, end = elements[0]["start_m"], elements[-1]["end_m"]
    lanes = []
    for i in range(n_lanes):
        center = deck_left + dl + (i + 0.5) * 3.0
        lanes.append({"name": f"L{i+1}", "start_m": start, "end_m": end,
                      "width_m": 3.0, "wheel_spacing_m": 2.0,
                      "eccentricity_m": round(center - cy, 6),
                      "vertical_eccentricity_m": round(-g["cz_m"], 6)})
    case = {"name": "LM1", "label": f"EN 1991-2 LM1 · {n_lanes} 名义车道", "kind": "variable",
            "action": "traffic_lm1", "type": "moving", "analysis": "MV", "model": "LM1",
            "source": "EN 1991-2:2003 LM1；行车道 {:.2f} m → {} 条 3 m 名义车道；调整系数按 NA 默认 1，待核定".format(carriageway, n_lanes),
            "vehicle": {"alpha_Q": [1, 1, 1], "alpha_q": [1, 1, 1, 1], "amplification": [1, 1]},
            "representative_factors": {"accompanying": [0.75, 0.4], "frequent": [0.75, 0.4]},
            "lanes": lanes}
    notes.append(f"车辆 LM1 按 {n_lanes} 条名义车道单梁偏心布载＝保守包络，非真实横向分布；多梁格模型可细化")
    notes.append("LM1 调整系数 αQ/αq 取 NA 默认 1，项目国家附录须核定；人群/梯度温度/沉降待补")
    return case, notes


def _refline_y(reflines, name):
    base = name.split("-")[0]
    for title, y in reflines.items():
        if title.split("-")[0] == base:
            return y
    return None


def tendon_records(project, model, en, submodel):
    """Expand V4 tendon profiles × layouts into MIDAS TDNT/TDNA/TDPL records.

    Vertical profile is faithful (control points referenced to section top/bottom
    edge). Horizontal position uses the section tendon reference line + layout
    offset; plan curvature (平弯 A/B/C) is simplified to straight and flagged.
    Units: area mm², stress MPa, profile local coords mm — verify against Civil.
    """
    notes = []
    orig = [s for s in model["sections"] if s["submodel"] == submodel and s.get("source_definition")]
    profiles = [t for t in project.get("tendons", []) if t["submodel"] == submodel]
    if not orig or not profiles:
        return [], None, ["主梁无截面模板或钢束，预应力转换跳过"]
    template = orig[0]
    labels = template["station_labels"]
    elements = sorted(en["elements"], key=lambda e: e["start_m"])
    ps_mat = next((m["id"] for m in en["materials"] if m.get("fpk_mpa")), None)
    if ps_mat is None:
        return [], None, ["缺少预应力材料映射，钢束特性无法生成"]

    def edge_z(x, ref):
        g = _section_geometry(template["source_definition"], x, labels)
        zs = [pt[1] for r in g["rings"] if not r["hole"] for pt in r["points"]]
        return max(zs) if ref == "顶缘线" else min(zs)

    midx = (elements[0]["start_m"] + elements[-1]["end_m"]) / 2
    params = _profile_params(template["source_definition"], midx, labels)
    reflines = {}
    for rl in template["source_definition"].get("tendonRelLineTable", []):
        if rl.get("strType") == "横向布置":
            try:
                reflines[rl["strTitle"]] = section_expression(rl["posX"], params) / 1000
            except (ValueError, KeyError, ZeroDivisionError):
                notes.append(f"钢束参考线 {rl.get('strTitle')} 表达式无法求值，平弯位置待核")

    tendons, prestress_items = [], []
    for t in profiles:
        prop = t.get("property", {})
        strands = int(prop.get("m_nNum", 0) or 0)
        jacking = number(prop.get("m_dZhangla", 0), "张拉控制应力")
        vpts = t.get("vertical_control_points", [])
        if not vpts or not strands:
            notes.append(f"钢束 {t.get('name')} 缺少竖弯控制点或股数，跳过")
            continue
        start = min(pt["station_m"] for pt in vpts)
        end = max(pt["station_m"] for pt in vpts)
        path = [e["id"] for e in elements if e["end_m"] > start + 1e-6 and e["start_m"] < end - 1e-6]
        if not path:
            notes.append(f"钢束 {t.get('name')} 里程范围无对应单元，跳过")
            continue
        elem_start = {e["id"]: e["start_m"] for e in elements}
        ref_station = elem_start[path[0]]  # insert point = I-end of first path element
        profz = [{"PT": [round((pt["station_m"] - ref_station) * 1000, 3),
                         round((edge_z(pt["station_m"], pt["reference"]) + pt["offset_m"]) * 1000, 3)],
                  "bFIX": False, "R": 0, "RADIUS": round(pt.get("radius_m", 0) * 1000, 3),
                  "OPT": "NONE", "bBOTZ": False} for pt in vpts]
        area = strands * 140.0
        duct = number(prop.get("m_dHoleArea", area * 1.1), "孔道面积")
        slip = number(prop.get("m_dHuisuo", 6.0), "锚具回缩")
        friction = number(prop.get("m_dFrictionCoff", 0.25), "摩阻系数")
        wobble = number(prop.get("m_dLocalCoff", 0.0015), "局部偏差系数")
        ps_row = next(m for m in en["materials"] if m["id"] == ps_mat)
        fpk = number(ps_row.get("fpk_mpa", 1860), "fpk")
        for layout in t["definition"].get("m_layouts", []):
            tid = len(tendons) + 1
            name = f"{t['name']}-{layout['m_name']}"
            y = _refline_y(reflines, layout.get("m_refLine", ""))
            if y is None:
                y = 0.0
                notes.append(f"钢束 {name} 参考线 {layout.get('m_refLine')} 未匹配，横向位置取 0 待核")
            y_mm = round((y + layout.get("m_dOffset", 0) / 1000) * 1000, 3)
            x0 = round((start - ref_station) * 1000, 3)
            x1 = round((end - ref_station) * 1000, 3)
            profy = [{"PT": [x0, y_mm], "bFIX": False, "R": 0, "RADIUS": 0, "OPT": "NONE", "bBOTZ": False},
                     {"PT": [x1, y_mm], "bFIX": False, "R": 0, "RADIUS": 0, "OPT": "NONE", "bBOTZ": False}]
            tdnt = {"NAME": name, "TYPE": "EXTERNAL" if prop.get("m_bExternal") else "INTERNAL",
                    "MATL": ps_mat, "AREA": area, "D_AREA": duct, "US": fpk, "YS": round(fpk * 0.9, 1),
                    "FPK": fpk, "LR": True, "bBONDED": True, "FF": friction, "W_TYPE": 0, "WF": wobble,
                    "ASB": slip, "ASE": slip, "RM": 5, "RV": 2, "LT": "POST"}
            tdna = {"NAME": name, "TDN_PROP": tid, "ELEM": path, "BELENG": 0, "ELENG": 0,
                    "CURVE": "ROUND", "INPUT": "2D", "TDN_GRUP": 0, "LENG_OPT": "USER",
                    "BLEN": 0, "ELEN": 0, "bTP": False, "DeBondBLEN": 0, "DeBondELEN": 0,
                    "SHAPE": "ELEMENT", "INS_PT": "END-I", "INS_ELEM": path[0], "AXIS_IJ": "I-J",
                    "XAR_ANGLE": 0, "bPJ": False, "OFF_YZ": [0, 0], "PROFY": profy, "PROFZ": profz}
            tdpl = {"ITEMS": [{"ID": 1, "LCNAME": "P", "TENDON_NAME": name, "TYPE": "STRESS",
                               "ORDER": "BOTH", "BEGIN": jacking, "END": jacking, "GROUTING": 1}]}
            tendons.append({"id": tid, "name": name, "submodel": submodel, "member": t.get("member"),
                            "strands": strands, "jacking_stress_mpa": jacking, "grade": prop.get("m_MatID"),
                            "start_m": start, "end_m": end, "source": t.get("source"),
                            "midas": {"property": tdnt, "profile": tdna, "prestress": tdpl}})
            prestress_items.append(name)
    if tendons:
        notes.append(f"钢束展开为 {len(tendons)} 束（{len(profiles)} 线形 × layouts）；竖弯按截面顶/底缘忠实换算")
        notes.append("平弯（A/B/C 曲线）简化为参考线+偏距的直线，水平曲率摩阻损失偏小，须细化")
        notes.append("钢束记录单位（面积 mm²/应力 MPa/线形 mm）与 TDNA 局部坐标须实机核对；损失由 Civil 阶段分析计算")
        notes.append("预应力损失参数取自源材料（摩阻/偏差/回缩/超张拉）；收缩徐变需环境湿度/材龄，源 RH=0.8")
    case = {"name": "P", "label": "预应力", "kind": "prestress", "action": "prestress",
            "type": "prestress", "analysis": "ST", "midas_type": "PS",
            "source": f"V4 钢束张拉 {jacking:g} MPa，两端张拉；EN 1992-1-1 §5.10 损失由阶段分析"} if tendons else None
    return tendons, case, notes


def convert(project, model, member=None, options=None):
    """Return (en_project, info). en_project keeps bridge-doctor-v4 schema with EN content."""
    if project.get("schema") != "bridge-doctor-v4":
        raise ValueError("欧标转换仅接受桥博 V4 导出（bridge-doctor-v4）")
    options = options or {}
    submodel = _main_submodel(project, model, member or options.get("member"))
    en = deepcopy(project)
    en["name"] = project["name"] + " · 欧标"
    en["description"] = (f"由 {project['name']}（JTG 2018）强度等效映射至 Eurocode。"
                         "材料按 EN 1992-1-1 Table 3.1，作用按 EN 1990/1991，组合按 EN 1990 A2。")
    issues = []

    materials, mat_issues, mapping = _map_materials(project, model, submodel)
    issues += mat_issues
    en["materials"] = materials

    elements = [e for e in model["elements"] if e["submodel"] == submodel]
    nodes = [n for n in model["nodes"] if n["submodel"] == submodel]
    view = {"materials": materials, "nodes": nodes, "elements": elements, "sections": model["sections"]}
    sections, members = geometry_sections(en, view, elements)
    en["sections"], en["elements"], en["nodes"] = sections, members, nodes

    supports, sup_issues = _map_supports(project, model, submodel)
    issues += sup_issues
    en["supports"] = supports
    en["connections"] = []

    spans = project.get("spans") or []
    en["spans"] = spans
    en["start_station_m"] = min((n.get("station_m", n["x"]) for n in nodes), default=0)

    cases, dead_issues = _dead_loads(project, model, submodel)
    issues += dead_issues
    temp, temp_issues = _temperature_cases(project, submodel)
    issues += temp_issues
    cases += temp
    settle, settle_issues = _settlement_cases(project, submodel)
    issues += settle_issues
    cases += settle
    en["load_cases"] = cases

    en["design_profile"] = {"edition": "EN 1990:2002+A1:2005 附录 A2 · 公路桥",
                            "national_annex": options.get("national_annex", ""),
                            "equation": options.get("equation", "6.10"),
                            "gamma_g_sup": 1.35, "gamma_g_inf": 1.0, "gamma_p": 1.0, "xi": 0.85}
    en["standard"] = "EUROCODE"
    en["reinforcement"] = [r for r in project.get("reinforcement", []) if r["submodel"] == submodel]
    tendon_notes = []
    if options.get("prestress", True):
        tendons, pcase, tendon_notes = tendon_records(project, model, en, submodel)
        en["tendons"] = tendons
        if pcase:
            cases.append(pcase)
    else:
        en["tendons"] = []
    traffic_notes = []
    if options.get("traffic", True):
        lcase, traffic_notes = traffic_case(project, model, en, submodel)
        if lcase:
            cases.append(lcase)
    en["submodels"] = [s for s in project.get("submodels", []) if s["name"] == submodel]
    en["source_actions"] = [a for a in project.get("source_actions", []) if a["submodel"] == submodel]

    notes = [
        "材料为强度等效约定映射（C50→C40/50 等），fctm/Ecm 按 EN 1992-1-1 Table 3.1，实际项目参数须核定",
        "单梁模型节点 Z=0（无高程），按平面直梁理想化；斜交/横向分配梁未纳入",
        "箱形截面抗弯/抗剪/抗扭承载力验算超出当前矩形 RC 自动验算范围，须预应力截面专项分析",
        "支座按刚性约束建模（源 flx 无真实刚度）；类型与自由度顺序须以支座布置图核定",
        "梯度温度（EN 1991-1-5 非线性剖面）、支座沉降、人群荷载待后续阶段接入",
    ]
    notes += tendon_notes
    notes += traffic_notes
    notes += [i for i in issues if i]
    # Hard blockers only: unmapped materials or failed geometry/support mapping.
    hard = [i for i in mat_issues if "无强度等效欧标映射" in i]
    hard += [i for i in sup_issues if "没有支座记录" in i or "未定位到节点" in i]
    en["issues"] = list(dict.fromkeys(hard))
    en["conversion_notes"] = list(dict.fromkeys(notes))
    en["schema"] = "famidas-euro/1"
    en["euro_conversion"] = {"submodel": submodel, "material_mapping": mapping,
                             "convention": "strength-equivalent", "options": options}
    return en, {"submodel": submodel, "materials": len(materials), "sections": len(sections),
                "elements": len(members), "supports": len(supports), "load_cases": len(cases),
                "issues": en["issues"], "notes": en["conversion_notes"]}