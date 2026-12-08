"""Traceable section checks, using MIDAS table units and explicit design combinations."""
from collections import defaultdict
from bisect import bisect_right
from itertools import accumulate
from math import isfinite, nextafter, pi, sqrt
import re

from .core.formula import Trace


def _positive(value, field):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"缺少 {field}") from None
    if isinstance(value, bool) or not isfinite(number) or number <= 0:
        raise ValueError(f"{field} 须为正有限数")
    return number


def rectangular_resistance(project, section, material, station_m, face):
    """At an internal bar cutoff use the weaker adjacent reinforcement layout."""
    bars = project.get("reinforcement", [])
    cutoff = any(str(s.get("section_id")) == str(section["id"]) and s.get("face") == face and
                 station_m in (s.get("start_m"), s.get("end_m")) for s in bars)
    if cutoff and 0 < station_m < sum(project.get("spans", [])):
        adjacent = [nextafter(station_m, direction) for direction in (float("-inf"), float("inf"))]
        return min((_resistance(project, section, material, station, face) for station in adjacent),
                   key=lambda result: result["resistance_kNm"])
    return _resistance(project, section, material, station_m, face)


def _resistance(project, section, material, station_m, face):
    """Singly reinforced rectangular block, EN 1992-1-1 §§3.1.7, 6.1.

    Tension bars at one effective depth, horizontal steel design plateau. Compression
    bars are conservatively ignored. This calculation only addresses one bending axis.
    """
    if face not in ("top", "bottom"):
        raise ValueError("需指定上缘或下缘受拉钢筋")
    if project.get("tendons") or str(section.get("type")).lower() not in ("rectangle", "rectangular", "rect"):
        raise ValueError("自动抗弯截面限无预应力矩形 RC")
    params = project.get("verification_parameters", {})
    fck = _positive(material.get("fck_mpa", section.get("fck_mpa")), "fck_mpa")
    if not 12 <= fck <= 50:
        raise ValueError("此矩形应力块实现限 12 ≤ fck ≤ 50 MPa")
    b = 1000 * _positive(section.get("width_m"), "width_m")
    d = _positive(section.get(f"d_{face}_mm"), f"d_{face}_mm")
    if d >= 1000 * _positive(section.get("height_m"), "height_m"):
        raise ValueError("受拉钢筋有效高度应小于截面高度")
    alpha = _positive(params.get("alpha_cc", 0.85), "αcc")
    gc = _positive(params.get("gamma_c", 1.5), "γc")
    gs = _positive(params.get("gamma_s", 1.15), "γs")
    fcd = alpha * fck / gc
    tension, area, max_yield = 0.0, 0.0, 0.0
    for bar in project.get("reinforcement", []):
        if str(bar.get("section_id")) != str(section["id"]) or bar.get("face") != face:
            continue
        if not bar["start_m"] <= station_m <= bar["end_m"]:
            continue
        count = _positive(bar.get("count"), "钢筋根数")
        if not count.is_integer():
            raise ValueError("钢筋根数应为整数")
        steel_area = count * pi * _positive(bar.get("diameter_mm"), "钢筋直径")**2 / 4
        fyd = _positive(bar.get("fyk_mpa"), "钢筋屈服强度") / gs
        max_yield = max(max_yield, fyd / 200000.0)
        tension += steel_area * fyd
        area += steel_area
    if not area:
        raise ValueError("此位置缺少相应受拉面的有效纵筋")
    x = tension / (0.8 * b * fcd)
    if x >= d or 0.0035 * (d-x) / x < max_yield:
        raise ValueError("受拉钢筋达不到设计屈服应变，需完整应变协调截面分析")
    z = d - 0.4 * x
    return {"resistance_kNm": tension * z / 1e6, "area_mm2": area, "d_mm": d, "x_mm": x,
            "z_mm": z, "fcd_mpa": fcd, "tension_kN": tension / 1000,
            "gamma_c": gc, "gamma_s": gs, "alpha_cc": alpha,
            "source": "EN 1992-1-1 §6.1 / JRC §5.2.2.3；单筋矩形纯弯、钢筋水平屈服段"}


def shear_resistance(project, section, material):
    """EN 1992-1-1 §6.2.3, vertical links; angle and effective web are project inputs."""
    data = section.get("shear_design") or {}
    if project.get("tendons") or not data.get("reference"):
        raise ValueError("需提供无预应力竖向箍筋数据及取值依据")
    params = project.get("verification_parameters", {})
    fck = _positive(material.get("fck_mpa"), "fck_mpa")
    if not 12 <= fck <= 50:
        raise ValueError("仅支持普通强度混凝土")
    theta = _positive(data.get("cot_theta"), "cotθ")
    if not 1 <= theta <= 2.5:
        raise ValueError("当前斜压杆角度适用范围为 1 ≤ cotθ ≤ 2.5")
    z = _positive(data.get("z_mm"), "z_mm")
    bw = _positive(data.get("bw_mm"), "bw_mm")
    asw = _positive(data.get("asw_mm2"), "asw_mm2")
    spacing = _positive(data.get("spacing_mm"), "spacing_mm")
    fywd = _positive(data.get("fywk_mpa"), "fywk_mpa") / _positive(params.get("gamma_s", 1.15), "γs")
    fcd = fck * _positive(params.get("alpha_cc", 0.85), "αcc") / _positive(params.get("gamma_c", 1.5), "γc")
    vrds = asw / spacing * z * fywd * theta / 1000
    vrdmax = bw * z * (0.6 * (1-fck/250)) * fcd / (theta + 1/theta) / 1000
    return {"resistance_kN": min(vrds, vrdmax), "vrds_kN": vrds, "vrdmax_kN": vrdmax,
            "cot_theta": theta, "source": f"EN 1992-1-1 §6.2.3，αcw = 1；{data['reference']}"}


def cracked_stress(width_mm, depth_mm, area_mm2, modular_ratio, moment_kNm):
    """Elastic transformed cracked section. JRC EUR 25193 EN §5.2.2.5."""
    b = _positive(width_mm, "截面宽度")
    d = _positive(depth_mm, "有效高度")
    na = _positive(modular_ratio, "换算模量比") * _positive(area_mm2, "受拉钢筋面积")
    x = 2*na*d / (na + sqrt(na*na + 2*b*na*d))
    inertia = b*x**3/3 + na*(d-x)**2
    m = abs(moment_kNm) * 1e6
    return {"x_mm": x, "inertia_mm4": inertia, "sigma_c_mpa": m*x/inertia,
            "sigma_s_mpa": m*modular_ratio*(d-x)/inertia}


def _service_stresses(project, section, material, station, element_id, label, samples, ids, moving_ids):
    spec = section.get("sls_design")
    if not spec:
        return []
    checks = []
    for kind, column in (("混凝土压应力", "c"), ("纵筋拉应力", "s")):
        point = {"item":f"{label} · {kind}", "kind":"service_stress", "section_id":section["id"],
                 "element_id":element_id, "station_m":station, "unit":"MPa", "status":"待求解",
                 "detail":"等待特征组合下纯弯内力。"}
        try:
            if not spec.get("reference"):
                raise ValueError("材料应力限值和有效模量比需要项目依据")
            modular = _positive(spec.get(f"n_{column}"), f"n_{column}")
            limit = _positive(spec.get(f"sigma_{column}_limit_mpa"), f"sigma_{column}_limit_mpa")
            orientation = project.get("verification_parameters", {}).get("positive_my_tension_face")
            if orientation not in ("top","bottom"):
                raise ValueError("需确认 positive_my_tension_face，以将特征弯矩定位至受拉面")
            rc = {face: rectangular_resistance(project,section,material,station,face) for face in ("bottom","top")}
            if any(max(abs(s[k]) for k in ("n","mz","torsion")) > 1e-4 for s in samples):
                raise ValueError("同时存在轴力、横向弯矩或扭矩，需复合应力分析")
            candidates = []
            for sample in samples:
                face = orientation if sample["my"] >= 0 else ("top" if orientation == "bottom" else "bottom")
                steel = rc[face]
                stress = cracked_stress(section["width_m"]*1000, steel["d_mm"], steel["area_mm2"],modular,sample["my"])
                candidates.append((stress[f"sigma_{column}_mpa"],sample,stress,face))
            if candidates:
                demand, sample, stress, face = max(candidates,key=lambda a:a[0])
                ratio = demand/limit
                present = {(s["combination"],s["branch"]) for s in samples}
                complete = ids == {s["combination"] for s in samples} and all(
                    (c,"max") in present and (c,"min") in present for c in moving_ids)
                point.update(status="超限" if ratio>1 else ("满足" if complete else "组合不全"),ratio=ratio,
                             demand=demand,resistance=limit,controlling=sample["combination"],part=sample["part"],
                             detail=f"开裂换算截面，受拉面 {face}，n={modular:g}，x={stress['x_mm']:.3f} mm。依据：{spec['reference']}")
        except (ValueError, TypeError, KeyError) as exc:
            point.update(status="待补资料", detail=str(exc))
        checks.append(point)
    return checks


def rows(table):
    """Normalize official headings (e.g. Moment-y) without guessing column positions."""
    normalize = lambda text: re.sub(r"[^a-z0-9]", "", str(text).lower())
    head = [normalize(item) for item in table.get("HEAD", [])]
    if not head or len(set(head)) != len(head):
        return
    for data in table.get("DATA", []):
        if isinstance(data, list) and len(data) == len(head):
            yield dict(zip(head, data))


def _combination(value):
    return re.sub(r"(?:\s*\((?:CB(?::(?:MAX|MIN))?|MAX|MIN)\)\s*)+$", "", str(value), flags=re.I).strip()


def _branch(value):
    match = re.search(r"(?:\(|:)(MAX|MIN)\)", str(value), flags=re.I)
    return match[1].lower() if match else ""


def _part_ratio(name):
    value = str(name).upper().strip().replace("PART", "").strip()
    if re.fullmatch(r"I(?:-END|\s*\[\s*\d+\s*\])?", value):
        return 0.0
    if re.fullmatch(r"J(?:-END|\s*\[\s*\d+\s*\])?", value):
        return 1.0
    return {"1/4": 0.25, "1/2": 0.5, "2/4": 0.5, "3/4": 0.75}.get(value)


def _lookup(items):
    return {str(item["id"]): item for item in items}


def _read(row, key):
    value = float(row[key])
    if not isfinite(value):
        raise ValueError(f"{key} 含非有限数值")
    return value


def _force_samples(table, ids):
    out = defaultdict(list)
    force = {"kn": 1, "n": 0.001, "mn": 1000}.get(str(table.get("FORCE")).lower())
    dist = {"m": 1, "mm": 0.001, "cm": 0.01}.get(str(table.get("DIST")).lower())
    if not force or not dist:
        return out
    for row in rows(table):
        case, part = _combination(row.get("load")), _part_ratio(row.get("part"))
        if case not in ids or part is None:
            continue
        try:
            sample = {"combination": case, "branch": _branch(row["load"]), "part": row["part"],
                      "my": _read(row, "momenty") * force * dist, "v": _read(row, "shearz") * force,
                      "n": _read(row, "axial") * force, "mz": _read(row, "momentz") * force * dist,
                      "torsion": _read(row, "torsion") * force * dist}
        except (ValueError, TypeError, KeyError):
            continue
        out[(str(row.get("elem")), part)].append(sample)
    return out


def _point_result(kind, label, element, station, section, material, project, samples, ids, moving_ids, specification):
    moment = kind == "flexure"
    unit = "kN·m" if moment else "kN"
    point = {"kind": kind, "item": label, "section_id": section["id"], "element_id": element["id"],
             "station_m": station, "unit": unit, "status": "待求解", "detail": "待提取全部 ULS 组合的 MIDAS 内力。"}
    try:
        if moment and specification and "mrd_positive_kNm" in specification:
            if not specification.get("source"):
                raise ValueError("输入抗力缺少来源")
            positive = _positive(specification.get("mrd_positive_kNm"), "正向抗力")
            negative = _positive(specification.get("mrd_negative_kNm"), "负向抗力")
            point["resistances"] = {"positive_kNm": positive, "negative_kNm": negative, "source": specification["source"]}
        elif moment:
            capacities = {face: rectangular_resistance(project, section, material, station, face) for face in ("top", "bottom")}
            point["resistances"] = capacities
            orientation = project.get("verification_parameters", {}).get("positive_my_tension_face")
            if orientation in capacities:
                positive = capacities[orientation]["resistance_kNm"]
                negative = capacities["bottom" if orientation == "top" else "top"]["resistance_kNm"]
            else:
                # Only flag a definitive failure when the actual tension face is known.
                positive = negative = min(v["resistance_kNm"] for v in capacities.values())
                point["orientation"] = "正 My 受拉缘未指定，按上下缘较小抗力筛查"
        else:
            point["resistances"] = shear_resistance(project, section, material)
            positive = negative = point["resistances"]["resistance_kN"]
    except (ValueError, KeyError, TypeError) as exc:
        point.update(status="待补资料", detail=str(exc))
        return point
    if samples:
        if any(abs(s["n"]) > 1e-4 or abs(s["torsion"]) > 1e-4 or abs(s["mz"]) > 1e-4 for s in samples):
            point.update(status="待专项验算", detail="存在轴力、横向弯矩或扭矩，需截面耦合验算。")
            return point
        key = "my" if moment else "v"
        def utilization(sample):
            return abs(sample[key]) / (positive if sample[key] >= 0 else negative)
        worst = max(samples, key=utilization)
        ratio = utilization(worst)
        present = {(s["combination"], s["branch"]) for s in samples}
        complete = ids == {s["combination"] for s in samples} and all(
            (name,"max") in present and (name,"min") in present for name in moving_ids)
        status = ("超限待复核" if "orientation" in point else "超限") if ratio > 1 else ("满足" if complete else "组合不全")
        point.update(demand=worst[key], resistance=positive if worst[key] >= 0 else negative, ratio=ratio,
                     controlling=worst["combination"] + (f" ({worst['branch']})" if worst["branch"] else ""),
                     part=worst["part"], status=status,
                     detail=point.get("orientation", "按 MIDAS 表的局部坐标系分量取最不利效应。"))
        if not complete:
            point["detail"] += " 部分 ULS 组合缺少该位置的输出。"
    return point


def _deflections(project, model, table, combinations):
    unit = {"m": 1000, "cm": 10, "mm": 1}.get(str(table.get("DIST", "")).lower())
    data = {}
    if unit:
        for row in rows(table):
            try:
                data[(str(row["node"]), _combination(row["load"]))] = _read(row, "dz") * unit
            except (ValueError, KeyError, TypeError):
                continue
    nodes = _lookup(model.get("nodes", []))
    checks = []
    for spec in project.get("deflection_checks", []):
        point = {"kind": "deflection", "item": spec.get("name", "支承弦相对挠度"),
                 "status": "待求解", "unit": "mm", "detail": "等待同一组合下观测节点和两支点的竖向位移。"}
        try:
            a, n, b = (str(spec[k]) for k in ("left_node", "node", "right_node"))
            xa, xn, xb = (float(nodes[k]["x"]) for k in (a,n,b))
            if not xa < xn < xb or not spec.get("source"):
                raise ValueError("需提供水平直梁跨度内节点及挠度限值依据")
            limit = _positive(spec.get("limit_mm"), "limit_mm")
            family = spec.get("family")
            ids = [c["name"] for c in combinations if c["family"] == family]
            if family not in ("SLS-CHAR", "SLS-FREQ", "SLS-QP") or not ids:
                raise ValueError("挠度需要明确的正常使用组合类别")
            if any(any(t["analysis"] == "MV" for t in c["terms"]) for c in combinations if c["family"] == family):
                raise ValueError("移动包络各节点极值车位不同，相对挠度需同一车位的并发位移")
            weight = (xn-xa)/(xb-xa)
            values = [(data[n, c]-(1-weight)*data[a, c]-weight*data[b, c], c) for c in ids
                      if all((k,c) in data for k in (a,n,b))]
            if values:
                delta, case = max(values, key=lambda pair: abs(pair[0]))
                ratio = abs(delta)/limit
                point.update(demand=delta, resistance=limit, ratio=ratio, controlling=case,
                             status="超限" if ratio > 1 else ("满足" if len(values)==len(ids) else "组合不全"),
                             detail=f"相对两端支承弦线，含指定组合中的全部作用；限值依据：{spec['source']}")
        except (ValueError, KeyError, TypeError) as exc:
            point.update(status="待补资料", detail=str(exc))
        checks.append(point)
    return checks


def _needs_fibre(section, project):
    """Whether a section has to be checked on the fibre kernel.

    The rectangular stress block only covers a plain singly reinforced
    rectangle without prestress. Anything else — a box girder, a hollow
    section, a pier with axial load — needs the strain compatible model.
    """
    if project.get("tendons"):
        return True
    kind = str(section.get("type", "")).lower()
    if kind in ("rectangle", "rectangular", "rect"):
        return False
    return bool(section.get("rings"))


def _fibre_result(kind, label, element, station, section, material, project, samples):
    """Run one check on the general fibre kernel."""
    from .core.formula import Trace
    from .section_checks import axial_bending_check, section_from_project, shear_check
    try:
        fibre_section = section_from_project(section, material,
                                             project.get("reinforcement", []), station)
    except (ValueError, TypeError, KeyError) as exc:
        return {"kind": kind, "item": label, "element_id": element.get("id"),
                "station_m": station, "status": "待补资料", "detail": str(exc)}
    # The trace records which formula produced the result, so that a reviewer
    # can read the derivation instead of only the verdict.
    trace = Trace(title=f"{label} · {kind}")
    if kind == "flexure":
        point = axial_bending_check(fibre_section, samples, label, element.get("id"),
                                    station, trace=trace)
    else:
        worst = max(samples, key=lambda s: abs(s["v"])) if samples else None
        point = shear_check(fibre_section, worst, label, element.get("id"), station,
                            code=project.get("eurocode_edition", "G2"), trace=trace)
    if len(trace):
        point["trace"] = trace.as_dict()
    return point


def _load_name(value):
    """The plain name of a load case in a result table.

    Civil writes the analysis type in brackets after the name: a static case
    is `NAME(ST)`, a moving load case `NAME(MV)` and a combination
    `NAME(CB)`. The verification compares against the names of the
    combinations, so the suffix has to come off.
    """
    return re.sub(r"\s*\((?:ST|MV|CB(?::(?:MAX|MIN))?|MAX|MIN)\)\s*$", "",
                  str(value), flags=re.I).strip()


def _number(value):
    """A number for a one line statement, or a dash when there is none."""
    if value is None:
        return "—"
    try:
        return f"{float(value):.4g}"
    except (TypeError, ValueError):
        return str(value)


def _reactions(table):
    """The reactions of the model, grouped by node and load combination."""
    unit = {"kn": 1, "n": 0.001, "mn": 1000}.get(str(table.get("FORCE")).lower())
    dist = {"m": 1, "mm": 0.001, "cm": 0.01}.get(str(table.get("DIST")).lower())
    out = defaultdict(dict)
    if not unit or not dist:
        return out
    for row in rows(table):
        node = row.get("node")
        case = _load_name(row.get("load"))
        if node is None or not case:
            continue
        try:
            out[str(node)][case] = {
                "fx": _read(row, "fx") * unit, "fy": _read(row, "fy") * unit,
                "fz": _read(row, "fz") * unit,
                "mx": _read(row, "mx") * unit * dist,
                "my": _read(row, "my") * unit * dist,
                "mz": _read(row, "mz") * unit * dist,
            }
        except (ValueError, TypeError, KeyError):
            continue
    return out


def _bearing_checks(project, model, tables, combinations):
    """The serviceability checks of the bearings, EN 1337.

    The reactions of the analysis drive the check: the shear strain of the
    rubber, the rotation of the bearing, the eccentricity of the reaction and
    the horizontal movement. A bearing whose analysis has not come back yet
    is reported as waiting for the solution rather than as satisfied.
    """
    from .codes import bearings
    reactions = _reactions(tables.get("reactions", {}))
    # The reaction table may report the static cases or the combinations
    # they belong to; both names are accepted so that a run that did not
    # write the combinations still gives the bearing its reaction.
    ids = {c["name"] for c in combinations if c["family"] == "ULS"}
    ids |= {str(c.get("name")) for c in project.get("load_cases", [])
            if isinstance(c, dict) and c.get("name")}
    checks = []
    for support in model.get("supports", []):
        pad = support.get("pad")
        node = support.get("node")
        if not pad or node is None:
            continue
        name = support.get("name") or f"支座 {node}"
        trace = Trace(title=f"{name} · EN 1337")
        try:
            area = _positive(pad["area_m2"], "支座橡胶有效面积")
            thickness = _positive(pad["rubber_thickness_m"], "橡胶层总厚")
            shear_modulus = float(pad.get("shear_modulus_kN_m2", 900.0))
            compression_modulus = float(pad.get("effective_compression_modulus_kN_m2", 500000.0))
        except (KeyError, ValueError) as exc:
            checks.append({"item": name, "kind": "bearing", "status": "待补资料",
                           "detail": f"支座参数不完整：{exc}"})
            continue
        cases = reactions.get(str(node), {})
        governing = None
        for case, value in cases.items():
            if ids and case not in ids:
                continue
            if governing is None or abs(value["fz"]) > abs(governing[1]["fz"]):
                governing = (case, value)
        if governing is None:
            checks.append({"item": name, "kind": "bearing", "status": "待求解",
                           "detail": "尚无该支座反力，待 MIDAS 求解回传"})
            continue
        case, value = governing
        family = support.get("family") or support.get("bearing_family") or "ELASTOMERIC"
        result = bearings.bearing_check(
            family, area, thickness, shear_modulus, compression_modulus,
            vertical_kN=value["fz"], horizontal_kN=max(abs(value["fx"]), abs(value["fy"])),
            moment_kNm=max(abs(value["mx"]), abs(value["my"]), abs(value["mz"])),
            trace=trace)
        if len(trace):
            result["trace"] = trace.as_dict()
        ratio = max((item["ratio"] for item in result["checks"]
                     if item["ratio"] is not None), default=None)
        checks.append({"item": name, "kind": "bearing", "status": result["status"],
                       "controlling": case, "ratio": ratio,
                       "detail": "、".join(
                           f"{item['name']} {_number(item['value'])}/{_number(item['limit'])}"
                           for item in result["checks"]),
                       "checks": result["checks"],
                       "evidence": result["evidence"].as_dict()})
    return checks


def _foundation_checks(project):
    """The checks of the foundations, EN 1997-1.

    The project describes every foundation it knows: a pile group with its
    soil layers, or a spread foundation with its bearing capacity. A
    foundation without its geotechnical data is reported as waiting for the
    report rather than being checked against an assumed value.
    """
    from .codes.eurocode import foundation
    checks = []
    for record in project.get("foundations", []) or []:
        name = record.get("name") or "基础"
        trace = Trace(title=f"{name} · EN 1997-1")
        try:
            kind = str(record.get("type", "pile_group"))
            if kind in ("pile_group", "pile", "piles"):
                capacity = foundation.pile_axial_capacity(
                    record.get("layers", []), record["diameter_m"],
                    base_area_m2=record.get("base_area_m2"),
                    qb_kpa=record.get("qb_kpa"),
                    gamma_r=record.get("gamma_r", 1.4), trace=trace)
                group = None
                count = int(record.get("pile_count", 1))
                if count > 1:
                    group = foundation.pile_group_capacity(
                        capacity["design_kN"], count, record["spacing_m"],
                        record["diameter_m"], gamma_r=record.get("gamma_r", 1.4),
                        trace=trace)
                demand = abs(float(record.get("vertical_kN", 0.0)))
                resistance = group["group_design_kN"] if group else capacity["design_kN"]
                ratio = demand / resistance if resistance else None
                status = ("超限" if ratio and ratio > 1 else
                          "满足" if ratio is not None else "待补资料")
                checks.append({"item": name, "kind": "foundation", "status": status,
                               "demand": demand, "resistance": resistance,
                               "ratio": ratio,
                               "detail": f"单桩 {capacity['design_kN']:.1f} kN"
                                         + (f"，群桩 {resistance:.1f} kN" if group else "")
                                         + "（EN 1997-1 附录 D）",
                               "trace": trace.as_dict(),
                               "evidence": capacity["evidence"].as_dict()})
                continue
            if kind in ("spread", "footing", "cap"):
                result = foundation.spread_bearing_capacity(
                    record["width_m"], record["length_m"], record["embedment_m"],
                    record["cohesion_kpa"], record["surcharge_kpa"],
                    record["gamma_kn_m3"], record["phi_deg"],
                    vertical_kN=record.get("vertical_kN"),
                    moment_kNm=record.get("moment_kNm"),
                    gamma_r=record.get("gamma_r", 1.4), trace=trace)
                demand = abs(float(record.get("vertical_kN", 0.0)))
                resistance = result["bearing_capacity_kN"]
                ratio = demand / resistance if resistance else None
                status = ("超限" if ratio and ratio > 1 else
                          "满足" if ratio is not None else "待补资料")
                checks.append({"item": name, "kind": "foundation", "status": status,
                               "demand": demand, "resistance": resistance,
                               "ratio": ratio,
                               "detail": f"极限承载力 {result['qult_kpa']:.1f} kPa，"
                                         f"偏心折减 {result['reduction']:.3f}",
                               "trace": trace.as_dict(),
                               "evidence": result["evidence"].as_dict()})
                continue
            checks.append({"item": name, "kind": "foundation", "status": "待补资料",
                           "detail": f"未知的基础形式 {kind}"})
        except (KeyError, ValueError, TypeError) as exc:
            checks.append({"item": name, "kind": "foundation", "status": "待补资料",
                           "detail": f"基础参数不足：{exc}"})
    return checks


def check_model(project, model, combinations, results):
    model = model or {}
    tables = (results or {}).get("tables", {})
    ids = {c["name"] for c in combinations if c["family"] == "ULS"}
    moving_ids = {c["name"] for c in combinations if c["family"] == "ULS" and any(t["analysis"] == "MV" for t in c["terms"])}
    samples = _force_samples(tables.get("beam_forces", {}), ids)
    char_ids = {c["name"] for c in combinations if c["family"] == "SLS-CHAR"}
    char_moving = {c["name"] for c in combinations if c["name"] in char_ids and any(t["analysis"] == "MV" for t in c["terms"])}
    char_samples = _force_samples(tables.get("beam_forces", {}), char_ids)
    elems, nodes = _lookup(model.get("elements", [])), _lookup(model.get("nodes", []))
    sections, materials = _lookup(project.get("sections", [])), _lookup(project.get("materials", []))
    checks = []
    if project.get("check_points"):
        targets = project["check_points"]
    else:
        stations = {}
        start = float(project.get("start_station_m", 0))
        for idx, length in enumerate(project.get("spans", [])):
            stations[round(start, 7)] = f"支点 {idx+1}"
            stations[round(start+length/2, 7)] = f"第 {idx+1} 跨跨中"
            start += length
            stations[round(start, 7)] = f"支点 {idx+2}"
        targets = []
        for elem in elems.values():
            for side, ratio in (("i", 0.0), ("j", 1.0)):
                node = nodes.get(str(elem.get(side)), {})
                station = round(node.get("station_m", node.get("x", -1e20)), 7)
                if station in stations:
                    targets.append({"element_id": elem["id"], "part_ratio": ratio,
                                    "name": f"{stations[station]} · {side.upper()}端"})
        # Supplement geometric stations with actual sample extrema in each span
        # and section type. Use the element centre to assign a shared support
        # to its correct span side.
        limits = list(accumulate(project.get("spans", []), initial=float(project.get("start_station_m", 0))))
        extrema = {}
        for (elem_id, part), sample_list in samples.items():
            elem = elems.get(elem_id, {})
            ni, nj = nodes.get(str(elem.get("i")), {}), nodes.get(str(elem.get("j")), {})
            if not ni or not nj or len(limits)<2:
                continue
            centre = (ni.get("station_m", ni["x"]) + nj.get("station_m", nj["x"]))/2
            span = max(1,min(len(limits)-1,bisect_right(limits,centre)))
            for sample in sample_list:
                for component in ("my","v"):
                    value = sample[component]
                    sign = "正" if value>=0 else "负"
                    key = (span, str(elem["section"]), component, sign)
                    if key not in extrema or abs(value)>extrema[key][0]:
                        extrema[key] = (abs(value), elem_id, part)
        covered = {(str(t["element_id"]), t["part_ratio"], kind) for t in targets for kind in ("flexure","shear")}
        for (span, _section, component, sign), (_, elem_id, part) in extrema.items():
            kind = "flexure" if component=="my" else "shear"
            key = (elem_id, part, kind)
            if key not in covered:
                targets.append({"element_id": elems[elem_id]["id"], "part_ratio": part, "kind":kind,
                                "name":f"第 {span} 跨 {sign}{'弯矩' if component=='my' else '剪力'}采样极值"})
                covered.add(key)
    for spec in targets:
        elem_id = str(spec.get("element_id"))
        elem = elems.get(elem_id, {})
        section = sections.get(str(elem.get("section")))
        if not section:
            checks.append({"item": spec.get("name", "指定截面"), "status": "待补资料", "detail": "找不到对应单元或截面"})
            continue
        material = materials.get(str(elem.get("material")), {})
        ratio = spec.get("part_ratio", 0.0)
        if ratio not in (0.0, .25, .5, .75, 1.0):
            checks.append({"item": spec.get("name", "指定截面"), "status": "待补资料", "detail": "截面位置须对应表格的 I、1/4、1/2、3/4、J 输出位置"})
            continue
        ni, nj = nodes.get(str(elem.get("i")), {}), nodes.get(str(elem.get("j")), {})
        if "x" not in ni or "x" not in nj:
            continue
        si, sj = ni.get("station_m", ni["x"]), nj.get("station_m", nj["x"])
        station = (1-ratio)*si + ratio*sj
        for kind in ([spec["kind"]] if "kind" in spec else ["flexure", "shear"]):
            if kind not in ("flexure", "shear"):
                continue
            label = f"{spec.get('name', '控制截面')} · " + ("抗弯" if kind == "flexure" else "抗剪")
            point_samples = samples.get((elem_id, ratio), [])
            # A section the rectangular stress block cannot represent, such as
            # a box girder or a pier shaft, is checked on the fibre kernel.
            if _needs_fibre(section, project):
                checks.append(_fibre_result(kind, label, elem, station, section, material,
                                            project, point_samples))
                continue
            checks.append(_point_result(kind, label, elem, station, section, material, project,
                                        point_samples, ids, moving_ids, spec))
        if not spec.get("kind") or spec["kind"] == "service_stress":
            checks.extend(_service_stresses(project,section,material,station,elem["id"],spec.get("name","控制截面"),
                                            char_samples.get((elem_id, ratio), []),char_ids,char_moving))
    checks.extend(_deflections(project, model, tables.get("displacements", {}), combinations))
    checks.extend(_bearing_checks(project, model, tables, combinations))
    checks.extend(_foundation_checks(project))
    coverage = [
        {"item":"持久状况作用组合", "status":"已生成" if combinations else "待补资料", "detail":"STR 与三种正常使用组合，须复核国家附录、源作用的完整性和适用性。"},
        {"item":"主梁纵向抗弯", "status":"已列控制截面" if any(c.get("kind")=="flexure" for c in checks) else "待补资料", "detail":"默认核对支点、跨中及每跨各截面类型的已采样内力极值。网格间的真实极值和构造突变需复核。"},
        {"item":"主梁抗剪与抗扭", "status":"部分实现", "detail":"竖向箍筋抗剪须给出有效腹板宽度、箍筋和压杆角。剪扭耦合与纵向附加拉力待核。"},
        {"item":"交通与疲劳", "status":"待专项验算", "detail":"车道布置、移动包络、疲劳荷载模型、应力幅与累积损伤。"},
        {"item":"正常使用与耐久性", "status":"部分实现", "detail":"支持特征组合下单筋矩形开裂换算截面的混凝土及钢筋应力、项目指定的支承弦相对挠度。整体开裂刚度、徐变历程及裂缝宽度另核。"},
        {"item":"预应力与施工阶段", "status":"待核适用性", "detail":"束形、张拉顺序、锚固区、即时及长期损失、收缩徐变与施工转换。"},
        {"item":"支座连接", "status":"已按反力验算" if any(c.get("kind")=="bearing" for c in checks) else "待补资料",
         "detail":"按 EN 1337 核对橡胶支座剪切应变、支座转角、反力偏心距与水平位移；固定、导向与伸缩支座的布置须与伸缩缝位置一致。"},
        {"item":"下部结构与基础", "status":"已按地勘验算" if any(c.get("kind")=="foundation" for c in checks) else "待补资料",
         "detail":"按 EN 1997-1 附录 D 核对单桩竖向承载力与群桩折减，按 §7.2 核对浅基础承载力；墩柱二阶效应与承台冲切须另行给出。"},
        {"item":"横向、局部与其他", "status":"待专项验算", "detail":"桥面板、横隔板、集中承压、横向分布与构造突变；其他设计状况按项目条件补入。"},
    ]
    return checks, coverage
