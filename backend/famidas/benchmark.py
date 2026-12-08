"""Independent elastic line-beam benchmark using Clapeyron's three-moment theorem.

Sign convention: positive displacement and distributed load are upward, and
positive bending moment puts the bottom fibre in tension. All spans receive the
same line load, with constant EI, zero settlement and free support rotations.
"""
from __future__ import annotations

import math
from itertools import accumulate


def _interior_moments(spans, load):
    diagonal, rhs, upper = [], [], []
    for i, (left, right) in enumerate(zip(spans, spans[1:])):
        diagonal.append(2 * (left + right))
        upper.append(right)
        rhs.append(load * (left**3 + right**3) / 4)
        if i:
            factor = left / diagonal[i - 1]
            diagonal[i] -= factor * upper[i - 1]
            rhs[i] -= factor * rhs[i - 1]
    moments = [0.] * (len(spans) + 1)
    for i in reversed(range(len(rhs))):
        moments[i + 1] = (rhs[i] - upper[i] * moments[i + 2]) / diagonal[i]
    return moments


def solve_spans(spans, load, ei):
    if not spans or not all(math.isfinite(length) and length > 0 for length in spans):
        raise ValueError("跨径必须为正值")
    if not math.isfinite(ei) or ei <= 0 or not math.isfinite(load):
        raise ValueError("弯曲刚度及荷载无效")
    moments = _interior_moments(spans, load)
    reactions, values = [0.] * len(moments), []
    start = 0.
    for index, length in enumerate(spans):
        ma, mb = moments[index:index + 2]
        left = (mb - ma) / length - load * length / 2
        reactions[index] += left
        reactions[index + 1] += -load * length - left
        slope_ei = -(ma * length / 2 + left * length**2 / 6 + load * length**3 / 24)
        offsets = {0., length / 2, length}
        if load and 0 < -left / load < length:
            offsets.add(-left / load)
        for x in sorted(offsets):
            moment = ma + left * x + load * x**2 / 2
            displacement = (slope_ei*x + ma*x**2/2 + left*x**3/6 + load*x**4/24) / ei
            values.append(dict(x_m=start+x, span=index+1, m_knm=moment, v_kn=left+load*x,
                               uz_mm=1000*displacement))
        start += length
    return values, reactions


def benchmark(project, model, rules):
    """Return no result when geometric, constitutive or loading assumptions differ."""
    section_list, material_list = model.get("sections", []), model.get("materials", [])
    if (project.get("schema") != "famidas/1" or model.get("issues") or project.get("issues")
            or len(section_list) != 1 or len(material_list) != 1 or project.get("tendons")
            or project.get("connections") or section_list[0].get("type") != "rectangle"):
        return None
    positions = [0., *accumulate(project["spans"])]
    supports = sorted(project["supports"], key=lambda s: s["station_m"])
    if (len(supports) != len(positions) or any(
        not math.isclose(s["station_m"], x, abs_tol=1e-8)
        or len(s.get("restraint", "")) != 6 or s["restraint"][2] != "1"
        or s["restraint"][4] != "0" or s.get("stiffness") or s.get("spring")
        for s,x in zip(supports, positions))):
        return None
    nodes = model.get("nodes", [])
    if not nodes or any(abs(n["z"] - nodes[0]["z"]) > 1e-8 or
                        abs(n["y"] - nodes[0]["y"]) > 1e-8 for n in nodes):
        return None
    section, material = section_list[0], material_list[0]
    area = section["width_m"] * section["height_m"]
    ei = material["e_kN_m2"] * section["width_m"] * section["height_m"]**3 / 12
    loads = {}
    for case in project.get("load_cases", []):
        if (case.get("analysis", "ST") != "ST" or case.get("direction","GZ") != "GZ"
                or any(key in case for key in ("elements","start_m","end_m","loads","scale"))):
            return None
        if case["type"] == "self_weight":
            value = -area * material["weight_kN_m3"]
        elif case["type"] == "uniform":
            value = case["value"]
        else:
            return None
        loads[case["name"]] = value
    if not loads:
        return None
    combos = {c["name"]: c for c in rules["combinations"]}
    intensities = {**loads, **{name: sum(loads[t["case"]]*t["factor"] for t in c["terms"])
                              for name,c in combos.items()}}
    # Keep every independent case and the two extremal design intensities in
    # each family. Superposition is exact for identical full-length patterns.
    governing = list(loads)
    for family in dict.fromkeys(c["family"] for c in combos.values()):
        names = [name for name,c in combos.items() if c["family"] == family]
        governing.extend((min(names, key=intensities.get), max(names, key=intensities.get)))
    stations, reactions, checks = [], [], []
    from .verification import rectangular_resistance
    for name in dict.fromkeys(governing):
        values, rz = solve_spans(project["spans"], intensities[name], ei)
        stations.extend(dict(case=name, **v) for v in values)
        reactions.extend(dict(case=name,x_m=x,rz_kn=r) for x,r in zip(positions,rz))
        if combos.get(name, {}).get("family") == "ULS" and rules["standard"] == "EUROCODE":
            for face, choose in (("bottom", max),("top", min)):
                target = choose(values, key=lambda v:v["m_knm"])
                demand = target["m_knm"]
                if (face == "top" and demand >= 0) or (face == "bottom" and demand <= 0):
                    continue
                try:
                    capacity = rectangular_resistance(project, section, material, target["x_m"], face)
                except ValueError:
                    continue
                mr = capacity["resistance_kNm"]
                checks.append(dict(case=name,face=face,x_m=target["x_m"],m_knm=demand,
                                   resistance_kNm=mr,utilization=abs(demand)/mr))
    return dict(method="Clapeyron 三弯矩方程",scope="等截面直线连续梁，全跨同布均布荷载，线弹性刚度，支点无沉降、竖向固定且绕横轴自由转动。",
                stations=stations,supports=reactions,checks=checks,ei_knm2=ei,
                notes=["向上位移、反力为正，下缘受拉为正弯矩。列出支点、跨中和跨内零剪力点。",
                       "各组合族保留全跨同布荷载强度的两个包络端点；不考虑活载不利布置、徐变、开裂及施工过程。"])
