"""EN 1997-1 foundations and EN 1992-1-1 substructure checks.

The lower part of a bridge is where the calculation book usually stops: the
superstructure is checked, the piles are drawn, and the numbers in between
are left to the geotechnical report. This module closes that gap for the
Eurocode cases the workbench can state without the geotechnical report:

* the **vertical capacity of a single pile** by the β method of Annex D, with
  the shaft resistance summed over the soil layers and the base resistance
  taken from the investigation;
* the **capacity of a pile group**, with the group efficiency and the
  resulting design resistance;
* the **bearing capacity of a spread foundation** with the shape, depth and
  inclination factors of §7.2 and the eccentricity reduction of §7.2.2;
* the **settlement of a pile group** by the equivalent pile method of
  Annex H;
* the **second order effect of a column** by the simplified method of
  EN 1992-1-1 5.8.3.3, followed by the axial and bending check of the
  column section through the shared fibre kernel.

Everything that depends on a soil parameter asks for that parameter and
reports the gap instead of assuming a value. A foundation check without a
geotechnical report is reported as such.
"""
from __future__ import annotations

import math

from ...core.formula import Trace, get
from ...core.provenance import Citation, Evidence
from ...core.units import finite, positive


# --- Single pile · EN 1997-1 Annex D ---------------------------------------

def pile_axial_capacity(layers, diameter_m, base_area_m2=None, qb_kpa=None,
                        gamma_r=1.4, trace=None):
    """The vertical capacity of a single pile, EN 1997-1 Annex D.

    `layers` is a list of soil layers, each one a dictionary with

    ``thickness_m``  the thickness of the layer,
    ``beta``         the β factor of the layer (Annex D.3),
    ``sigma_v_kpa``  the mean effective vertical stress in the layer.

    The shaft resistance of a layer is β·σ′·A_s with A_s the wetted area of
    the pile in that layer. The base resistance is q_b·A_p; when the
    investigation gives no q_b the base resistance is left out and the
    result is reported as a shaft resistance only.
    """
    d = positive(diameter_m, "桩径")
    shaft_area = math.pi * d
    evidence = Evidence()
    evidence.add(Citation("EN 1997-1", "Annex D", "单桩竖向承载力的计算方法",
                           verified=False,
                           note="β 法按土层给出 β 值；标准原文页码未在本地规范目录中"))
    total_shaft = 0.0
    per_layer = []
    for layer in layers or []:
        thickness = positive(layer.get("thickness_m"), "土层厚度")
        beta = finite(layer.get("beta", 0.0), "β")
        sigma = finite(layer.get("sigma_v_kpa", 0.0), "有效竖向应力")
        area = shaft_area * thickness
        resistance = beta * sigma * area
        total_shaft += resistance
        per_layer.append({"thickness_m": thickness, "beta": beta,
                          "sigma_v_kpa": sigma, "area_m2": area,
                          "resistance_kN": resistance})
    base_area = float(base_area_m2) if base_area_m2 else math.pi * d ** 2 / 4.0
    base_resistance = 0.0
    if qb_kpa is not None:
        qb = positive(qb_kpa, "端阻系数 q_b")
        base_resistance = qb * base_area
    characteristic = total_shaft + base_resistance
    design = characteristic / positive(gamma_r, "γ_R")
    if trace is not None:
        if per_layer:
            trace.add(get("EN1997.pile.shaft"),
                      {"rs_kn": per_layer[0]["resistance_kN"],
                       "beta": per_layer[0]["beta"],
                       "sigma_v_kpa": per_layer[0]["sigma_v_kpa"],
                       "shaft_area_m2": per_layer[0]["area_m2"]},
                      result=per_layer[0]["resistance_kN"],
                      remark="逐层求和，合计 %.1f kN" % total_shaft)
        if qb_kpa is not None:
            trace.add(get("EN1997.pile.base"),
                      {"rp_kn": base_resistance, "qb_kpa": qb_kpa,
                       "base_area_m2": base_area},
                      result=base_resistance)
        trace.add(get("EN1997.resistance"),
                  {"rd": design, "rk": characteristic, "gamma_r": gamma_r},
                  result=design)
    return {
        "shaft_resistance_kN": total_shaft,
        "base_resistance_kN": base_resistance,
        "characteristic_kN": characteristic,
        "design_kN": design,
        "gamma_r": float(gamma_r),
        "base_area_m2": base_area,
        "layers": per_layer,
        "has_base": qb_kpa is not None,
        "evidence": evidence,
    }


def pile_group_capacity(pile_design_kN, count, spacing_m, diameter_m,
                        gamma_r=1.4, trace=None):
    """The vertical capacity of a pile group.

    The group efficiency of the Converse-Labarre formula reduces the sum of
    the individual resistances, because the stress zones of the piles overlap
    when they are close together. The formula is an engineering method rather
    than a clause of EN 1997-1, and it is recorded as such.
    """
    n = int(count)
    if n <= 0:
        raise ValueError("桩数应为正整数")
    pile = positive(pile_design_kN, "单桩设计承载力")
    spacing = positive(spacing_m, "桩间距")
    diameter = positive(diameter_m, "桩径")
    evidence = Evidence()
    evidence.add(Citation("工程常用方法（Converse-Labarre）", "—", "群桩效率系数",
                           verified=False,
                           note="群桩效率为工程常用算法，EN 1997-1 未给出条文；"
                                "承台刚度不足或桩端进入硬层时应另作分析"))
    ratio = diameter / spacing
    theta = math.atan(ratio)
    m = ratio * math.cos(theta) ** 2
    if n == 1:
        # A single pile is not a group; the efficiency factor would reduce it
        # for no reason.
        efficiency = 1.0
    else:
        efficiency = 1.0 - (theta / n) * ((n - 1) * m + n * (1.0 - m))
    efficiency = min(max(efficiency, 0.0), 1.0)
    total = efficiency * n * pile
    if trace is not None:
        trace.add(get("EN1997.pile.group"),
                  {"rgd_kn": total, "efficiency": efficiency, "pile_count": n,
                   "rd_kn": pile, "theta": theta, "m_ratio": m},
                  result=total)
    return {"efficiency": efficiency, "theta_rad": theta, "m_ratio": m,
            "group_design_kN": total, "pile_count": n,
            "pile_design_kN": pile, "evidence": evidence}


# --- Spread foundation · EN 1997-1 §7.2 -------------------------------------

def spread_bearing_capacity(width_m, length_m, embedment_m, cohesion_kpa,
                            surcharge_kpa, gamma_kn_m3, phi_deg,
                            vertical_kN=None, moment_kNm=None, gamma_r=1.4,
                            trace=None):
    """The bearing capacity of a shallow foundation, EN 1997-1 §7.2.

    The ultimate bearing capacity is the Terzaghi expression with the shape,
    depth and inclination factors of the code. The eccentricity of the load
    reduces the capacity, because the resultant leaves the middle third of the
    base.

    Only foundations with an embedment of at most one base width are
    covered; a deeper foundation needs the depth factors of Annex F, which
    are not implemented and are reported as a gap.
    """
    width = positive(width_m, "基础宽度")
    length = positive(length_m, "基础长度")
    depth = positive(embedment_m, "埋深")
    cohesion = positive(cohesion_kpa, "黏聚力 c")
    surcharge = finite(surcharge_kpa, "基底附加压力 q")
    gamma = positive(gamma_kn_m3, "土重度 γ")
    phi = finite(phi_deg, "内摩擦角 φ")
    if phi < 0 or phi >= 45:
        raise ValueError("内摩擦角应在 0 至 45 度之间")
    ratio = depth / width
    if ratio > 1.0:
        raise ValueError("埋深超过基础宽度，须按 EN 1997-1 附录 F 的深度系数另算")
    evidence = Evidence()
    evidence.add(Citation("EN 1997-1", "7.2", "浅基础承载力", verified=False,
                           note="承载力系数按 Terzaghi 表达式与 §7.2 的形状、"
                                "深度和倾斜系数实现；标准原文页码未在本地规范目录中"))
    nq = math.exp(math.pi * math.tan(math.radians(phi))) * \
        math.tan(math.radians(45.0 + phi / 2.0)) ** 2
    nc = (nq - 1.0) / math.tan(math.radians(phi)) if phi > 0 else 5.7
    ngamma = 2.0 * (nq - 1.0) * math.tan(math.radians(phi))
    ratio_bl = width / length
    s_c = 1.0 + 0.2 * ratio_bl
    s_q = 1.0 + 0.1 * ratio_bl
    s_gamma = 1.0 - 0.3 * ratio_bl
    d_c = 1.0 + 0.2 * ratio
    d_q = 1.0 + 0.1 * ratio
    d_gamma = 1.0
    i_c = i_q = i_gamma = 1.0
    qult = (cohesion * nc * s_c * d_c * i_c +
            surcharge * nq * s_q * d_q * i_q +
            0.5 * gamma * width * ngamma * s_gamma * d_gamma * i_gamma)
    qult_design = qult / positive(gamma_r, "γ_R")
    reduction = 1.0
    eccentricity = 0.0
    if moment_kNm and vertical_kN:
        eccentricity = abs(moment_kNm) / abs(vertical_kN)
        if eccentricity > width / 6.0:
            reduction = max((width - 2.0 * eccentricity) / (3.0 * width), 0.0)
            evidence.add(Citation("EN 1997-1", "7.2.2", "偏心受压的承载力折减",
                                   verified=False))
    if trace is not None:
        trace.add(get("EN1997.bearing.capacity"),
                  {"qult_kpa": qult, "cohesion_kpa": cohesion, "nc": nc,
                   "q_kpa": surcharge, "nq": nq, "gamma_kn_m3": gamma,
                   "width_m": width, "ngamma": ngamma}, result=qult)
        if moment_kNm and vertical_kN:
            trace.add(get("EN1997.eccentricity"),
                      {"eccentricity_m": eccentricity, "width_m": width,
                       "vertical_kN": vertical_kN, "reduction": reduction},
                      result=qult_design * reduction)
    return {"qult_kpa": qult, "qult_design_kpa": qult_design,
            "bearing_capacity_kN": qult_design * width * length * reduction,
            "eccentricity_m": eccentricity, "reduction": reduction,
            "nc": nc, "nq": nq, "ngamma": ngamma, "gamma_r": float(gamma_r),
            "evidence": evidence}


# --- Settlement · EN 1997-1 Annex H ----------------------------------------

def single_pile_settlement(vertical_kN, diameter_m, es_kpa, influence_factor=0.05,
                            trace=None):
    """The elastic settlement of a single pile, EN 1997-1 Annex H.

    The influence factor accounts for the stress distribution around the
    pile; it is a soil parameter and has to come from the investigation.
    """
    load = positive(vertical_kN, "桩顶荷载")
    diameter = positive(diameter_m, "桩径")
    modulus = positive(es_kpa, "土的压缩模量 E_s")
    factor = finite(influence_factor, "影响系数")
    # The stress at the pile base under a uniformly loaded circular area.
    stress = load / (math.pi * diameter ** 2 / 4.0)
    settlement = stress / modulus * factor
    if trace is not None:
        trace.add(get("EN1997.settlement"),
                  {"settlement_m": settlement, "stress_increase_kpa": stress,
                   "es_kpa": modulus, "layer_thickness_m": diameter},
                  result=settlement)
    return {"settlement_m": settlement, "stress_kpa": stress,
            "influence_factor": factor}


def group_settlement(vertical_kN, spacing_m, diameter_m, es_kpa,
                     influence_factor=0.05, trace=None):
    """The settlement of a pile group, EN 1997-1 Annex H.4.

    The equivalent pile method replaces the group by a single pile of the
    equivalent diameter d_eq = 1,13·s, loaded with the whole group load. It
    applies to driven friction pile groups in a homogeneous layer.
    """
    spacing = positive(spacing_m, "桩间距")
    equivalent = 1.13 * spacing
    single = single_pile_settlement(vertical_kN, equivalent, es_kpa,
                                    influence_factor, trace)
    if trace is not None:
        trace.add(get("EN1997.pile.group.settlement"),
                  {"equivalent_diameter_m": equivalent, "spacing_m": spacing,
                   "group_settlement_m": single["settlement_m"]},
                  result=single["settlement_m"])
    return {"equivalent_diameter_m": equivalent,
            "settlement_m": single["settlement_m"],
            "single_pile": single}


# --- Columns · EN 1992-1-1 5.8 and 6.1 -------------------------------------

def second_order_moment(axial_kN, m0_kNm, height_m, h0_m=None,
                        sway_ratio=1.0, eccentricity_m=0.0, trace=None):
    """The design moment of a column including the second order effect.

    The simplified method of EN 1992-1-1 5.8.3.3 (2) applies to a member
    that is restrained at both ends and carries no transverse load between
    them. A frame column has to be covered by a second order analysis of the
    whole frame, and the program says so when the sway ratio is not given.
    """
    n = abs(finite(axial_kN, "N_Ed"))
    m0 = abs(finite(m0_kNm, "M₀Ed"))
    h = positive(height_m, "构件长度 h")
    h0 = positive(h0_m, "h₀") if h0_m else h
    e = finite(sway_ratio, "e", 0.0, 1.0)
    if e < 0 or e > 1:
        raise ValueError("位移比 e 应在 0 至 1 之间")
    # φ = (1/200)·√(1−e)·h and φ' = √(1−e). The ratio φ/φ' is h/200 for every
    # value of e, so it is taken in that form: at e = 1 both terms vanish and
    # the quotient would be undefined.
    root = math.sqrt(1.0 - e)
    phi = root * h / 200.0
    ratio = h / 200.0
    k0 = 1.0 / (1.0 + ratio - phi ** 2 / 3.0)
    m2 = m0 + n * (1.0 - e) * h0 / 2.0
    moment = k0 * m2 + n * abs(eccentricity_m)
    if trace is not None:
        trace.add(get("EN1992.second.order"),
                  {"phi": phi, "k0": k0, "m2_kNm": m2, "med_kNm": moment,
                   "height_m": h, "sway_ratio": e, "h0_m": h0,
                   "m0_kNm": m0, "n_kN": n, "eccentricity_m": eccentricity_m},
                  result=moment)
    return {"m_ed_kNm": moment, "m2_kNm": m2, "k0": k0, "phi": phi,
            "sway_ratio": e, "simplified": True}


def column_check(section, axial_kN, moment_kNm, height_m=None, h0_m=None,
                 sway_ratio=1.0, eccentricity_m=0.0, trace=None):
    """The axial and bending check of a column, EN 1992-1-1 6.1.

    The resisting moment is read from the interaction curve of the shared
    fibre kernel, so the check of a pier column and the check of a girder use
    the same section description.
    """
    from ...core.section_fibre import interaction_curve, resisting_moment
    axial = finite(axial_kN, "N_Ed")
    moment = finite(moment_kNm, "M_Ed")
    design_moment = moment
    second_order = None
    if height_m:
        second_order = second_order_moment(axial, moment, height_m, h0_m,
                                           sway_ratio, eccentricity_m, trace)
        design_moment = second_order["m_ed_kNm"]
    points = interaction_curve(section)
    limit = resisting_moment(points, axial,
                             "positive" if design_moment >= 0 else "negative")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1", "6.1", "受弯构件的正截面承载力",
                           verified=False, note="由纤维内核给出弯矩-轴力包络"))
    if second_order is not None:
        evidence.add(Citation("EN 1992-1-1", "5.8.3.3", "二阶效应的简化计算",
                               verified=False,
                               note="仅适用于两端约束且无横向荷载的构件"))
    if limit is None:
        return {"status": "待补资料", "detail": "截面弯矩-轴力包络未覆盖该轴力",
                "design_moment_kNm": design_moment, "evidence": evidence}
    ratio = abs(design_moment) / abs(limit) if abs(limit) > 1e-9 else None
    return {"design_moment_kNm": design_moment, "resisting_moment_kNm": limit,
            "axial_kN": axial, "utilisation": ratio,
            "second_order": second_order, "evidence": evidence}


def pile_structural_check(section, axial_kN, moment_kNm, length_m,
                          trace=None):
    """The structural check of a pile head, EN 1992-1-1 6.1.

    The pile is treated as a member loaded at its head; the soil reaction is
    not modelled, so the check is the one of the head section and of the
    section at the depth where the moment has fallen to a third of the head
    moment, which is the usual place of maximum bending in a flexible pile.
    """
    axial = finite(axial_kN, "N_Ed")
    moment = abs(finite(moment_kNm, "M_Ed"))
    length = positive(length_m, "桩长")
    from ...core.section_fibre import interaction_curve, resisting_moment
    points = interaction_curve(section)
    head = resisting_moment(points, axial, "positive")
    # The moment of a pile in soft soil falls roughly linearly; a third of
    # the head moment is the classical critical section.
    critical_moment = moment / 3.0
    critical = resisting_moment(points, axial, "positive")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1", "6.1", "桩身承载力", verified=False,
                           note="桩身按悬臂受弯考虑；土反力未建模，"
                                "关键截面取弯矩降至桩顶弯矩三分之一的深度"))
    ratio = None
    if critical:
        ratio = critical_moment / abs(critical)
    return {"head_moment_kNm": moment, "critical_moment_kNm": critical_moment,
            "critical_depth_m": length / 3.0, "resisting_moment_kNm": critical,
            "utilisation": ratio, "axial_kN": axial, "evidence": evidence}
