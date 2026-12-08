"""Section checks on the general fibre kernel.

The rectangular stress block path in `verification.py` covers a plain
reinforced concrete rectangle. This module adds the checks that need the
full section: an axial-bending interaction curve for any polygon, which is
what a box girder, a pier shaft or a pile needs, and the shear and punching
checks that go with it.

The same kernel serves every standard. What differs between codes is the
design strength of the materials and the partial factors, which the caller
supplies; the strain compatibility and the equilibrium are the same.
"""
from __future__ import annotations

import math

from .core import section_fibre as fibre
from .core.formula import Trace, get
from .core.units import finite, positive


def section_from_project(section, material, reinforcement, station_m=None,
                         alpha_cc=0.85, gamma_c=1.5, gamma_s=1.15):
    """Build a fibre section from the project records.

    The reinforcement rows that cover `station_m` are collected into steel
    layers at their depth. A layer without an explicit depth is placed from
    the cover and the bar diameter, measured from the tension face named by
    the row.
    """
    rings = section.get("rings")
    if not rings:
        width = finite(section.get("width_m"), "截面宽")
        height = finite(section.get("height_m"), "截面高")
        rings = [{"hole": False, "points": [[-width / 2, 0], [width / 2, 0],
                                            [width / 2, height], [-width / 2, height]]}]
    # The designer export names the material by its grade; the mechanical
    # properties come from the standard that grade belongs to.
    from .ingest.materials import resolve as resolve_material
    material = resolve_material(material)
    fck = positive(material.get("fck_mpa", section.get("fck_mpa")), "fck_mpa")
    fcd = finite(alpha_cc, "alpha_cc") * fck / positive(gamma_c, "gamma_c")
    ec = finite(material.get("e_kN_m2", 34000.0), "弹性模量") / 1000.0
    steel = []
    for row in reinforcement:
        if str(row.get("section_id")) != str(section.get("id")):
            continue
        if station_m is not None and "start_m" in row and "end_m" in row:
            if not row["start_m"] <= station_m <= row["end_m"]:
                continue
        count = finite(row.get("count", 0), "钢筋根数")
        diameter = positive(row.get("diameter_mm"), "钢筋直径")
        if count <= 0:
            continue
        area = count * math.pi * diameter ** 2 / 4.0
        depth = row.get("z_m")
        if depth is None:
            cover = finite(section.get("cover_m", 0.05), "保护层")
            _, _, z_min, z_max = _bounds(rings)
            if row.get("face") == "top":
                depth = z_max - cover - diameter / 2000.0
            else:
                depth = z_min + cover + diameter / 2000.0
        steel.append(fibre.SteelLayer(area_mm2=area, z_m=finite(depth, "钢筋深度"),
                                      fyk_mpa=positive(row.get("fyk_mpa", 500.0), "fyk"),
                                      name=str(row.get("name", "")), face=row.get("face", "")))
    return fibre.Section(name=str(section.get("name", "截面")), rings=rings,
                         fck_mpa=fck, fcd_mpa=fcd, ec_mpa=ec, steel=steel,
                         alpha_cc=finite(alpha_cc, "alpha_cc"))


def _bounds(rings):
    ys, zs = [], []
    for ring in rings:
        for y, z in ring["points"]:
            ys.append(y)
            zs.append(z)
    return min(ys), max(ys), min(zs), max(zs)


def axial_bending_check(section, samples, label, element_id, station_m,
                        params=None, trace=None):
    """Check an axial-bending pair against the interaction envelope.

    `samples` are the force samples extracted from the solver, each carrying
    the axial force and the bending moment. The check reports the worst
    utilisation and the combination that produced it.
    """
    params = params or {}
    point = {"kind": "axial_bending", "item": label, "element_id": element_id,
             "station_m": station_m, "unit": "kN·m", "status": "待求解",
             "detail": "等待 MIDAS 组合下的轴力与弯矩。"}
    try:
        points = fibre.interaction_curve(section, step_m=params.get("step_m", 0.02))
    except (ValueError, TypeError, KeyError) as exc:
        point.update(status="待补资料", detail=str(exc))
        return point
    if not samples:
        point["detail"] = "已生成压弯包络，尚无该位置的组合内力。"
        point["envelope"] = fibre.envelope(points)["positive"]
        return point
    worst, controlling = None, None
    for sample in samples:
        ratio = fibre.utilisation(points, sample["n"], sample["my"])
        if ratio is None:
            continue
        if worst is None or ratio > worst:
            worst, controlling = ratio, sample
    if worst is None:
        point.update(status="待补资料", detail="该位置的轴力或弯矩超出包络范围。")
        return point
    limit = fibre.resisting_moment(points, controlling["n"],
                                   "positive" if controlling["my"] >= 0 else "negative")
    point.update(demand=controlling["my"], resistance=limit, ratio=worst,
                 axial=controlling["n"], controlling=controlling["combination"],
                 part=controlling.get("part"),
                 status="超限" if worst > 1 else "满足",
                 detail=f"应变协调压弯包络，轴力 {controlling['n']:.1f} kN 时"
                        f"抗弯 {limit:.1f} kN·m。")
    point["envelope"] = fibre.envelope(points)["positive"]
    if trace is not None:
        trace.add(get("EN1992.pm.envelope"),
                  {"n_kN": controlling["n"], "m_kNm": controlling["my"]},
                  result=worst)
    return point


def shear_check(section, sample, label, element_id, station_m, code=None,
                rho_l=0.01, sigma_cp_mpa=0.0, cover_m=0.05, trace=None):
    """Shear resistance of a member without shear reinforcement."""
    from .codes.eurocode import g1, g2
    package = g2 if str(code or "G2").upper() in ("G2", "EN1992-2023") else g1
    _, _, z_min, z_max = section.bounds()
    height = z_max - z_min
    d = height - finite(cover_m, "保护层") - 0.016
    width = _width_mean(section)
    point = {"kind": "shear", "item": label, "element_id": element_id,
             "station_m": station_m, "unit": "kN", "status": "待求解",
             "detail": "等待 MIDAS 组合下的剪力。"}
    try:
        if package is g2:
            result = g2.shear_without_reinforcement(d, width, rho_l, section.fck_mpa,
                                                    sigma_cp_mpa, trace=trace)
        else:
            result = g1.shear_without_reinforcement(d, width, rho_l, section.fck_mpa,
                                                    sigma_cp_mpa, trace=trace)
    except (ValueError, TypeError, KeyError) as exc:
        point.update(status="待补资料", detail=str(exc))
        return point
    resistance = result["v_rd_c_kN"]
    if sample is None:
        point.update(resistance=resistance, detail="已计算抗剪承载力，尚无该位置的组合剪力。")
        return point
    demand = abs(sample["v"])
    ratio = demand / resistance if resistance else None
    point.update(demand=demand, resistance=resistance, ratio=ratio,
                 controlling=sample["combination"], part=sample.get("part"),
                 status="超限" if ratio and ratio > 1 else "满足",
                 detail=f"无箍筋抗剪，d = {d*1000:.0f} mm，bw = {width*1000:.0f} mm。")
    return point


def _width_mean(section):
    """Mean concrete width, used as the web width for a first check."""
    _, _, z_min, z_max = section.bounds()
    samples = [fibre._width_at(section, z_min + (z_max - z_min) * i / 20.0)
               for i in range(1, 20)]
    values = [w for w in samples if w > 0]
    return sum(values) / len(values) if values else 0.0


def punching_check(dv_m, u0_m, u1_m, rho_l, fck_mpa, force_kN, label,
                   beta=1.15, code="G2", trace=None):
    """Punching shear check for a footing or a cap beam."""
    from .codes.eurocode import g1, g2
    package = g2 if str(code or "G2").upper() in ("G2", "EN1992-2023") else g1
    point = {"kind": "punching", "item": label, "unit": "MPa", "status": "待求解",
             "detail": "等待 MIDAS 组合下的冲切力。"}
    try:
        if package is g2:
            result = g2.punching_resistance(dv_m, u1_m, u0_m, rho_l, fck_mpa,
                                            beta_e=beta, force_kN=force_kN)
        else:
            result = g1.punching_resistance(dv_m, u1_m, u0_m, rho_l, fck_mpa,
                                            beta=beta, force_kN=force_kN)
    except (ValueError, TypeError, KeyError) as exc:
        point.update(status="待补资料", detail=str(exc))
        return point
    ratio = result.get("utilisation")
    point.update(demand=result.get("v_ed_mpa"), resistance=result.get("v_rd_c_mpa"),
                 ratio=ratio, beta=beta,
                 status="超限" if ratio and ratio > 1 else "满足",
                 detail=f"控制周界 u1 = {u1_m:.3f} m，u0 = {u0_m:.3f} m，"
                        f"dv = {dv_m*1000:.0f} mm。")
    return point
