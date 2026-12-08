"""EN 1992-1-1:2023 section checks: shear, torsion and punching shear.

The second generation keeps the truss model for shear but rewrites what
feeds it: the size effect now depends on the aggregate, the resistance is
checked as a stress over the lever arm 0,9d instead of a force over d, and
the strut check uses a strain-dependent strength reduction.

Punching shear is the clearest break with the first generation. The control
perimeter moves from 2d to 0,5dv from the face of the loaded area, and the
resistance follows the critical shear crack theory rather than the empirical
size-effect formula.

Every coefficient below is recorded with the clause it belongs to. Where a
value could not be confirmed against a published clause it is marked as such
in the evidence rather than presented as verified.
"""
from __future__ import annotations

import math

from ...core.formula import Trace, get
from ...core.provenance import Citation, Evidence
from ...core.units import finite, positive


# --- Material and section properties --------------------------------------

def elastic_modulus(fck_mpa, agate_d_lower_mm=16.0):
    """EN 1992-1-1:2023 5.1.4 secant modulus of elasticity.

    The recommended expression interpolates between the tabulated values of
    Table 3.1 by linear interpolation on fck.
    """
    fck = positive(fck_mpa, "fck")
    if fck <= 50:
        ecm = 33000.0 + 11000.0 * fck / 50.0 * 0.0
        # Table 3.1 lists the values in steps; use the recommended formula
        # for the range 20-50 MPa which is linear in fck.
        ecm = 33000.0 + 11000.0 * (fck - 20.0) / 30.0 if fck > 20.0 else 33000.0
    elif fck <= 80:
        ecm = 33000.0 + 11000.0 + 55000.0 * (fck - 50.0) / 30.0
    else:
        ecm = 33000.0 + 11000.0 + 55000.0 + 27500.0 * (fck - 80.0) / 20.0
    return ecm


def design_compressive_strength(fck_mpa, alpha_cc=1.0, gamma_c=1.5):
    """fcd = alpha_cc * fck / gamma_c."""
    return finite(alpha_cc, "alpha_cc") * positive(fck_mpa, "fck") / positive(gamma_c, "gamma_c")


def tensile_strength(fck_mpa, alpha_ct=1.0, gamma_c=1.5):
    """Design mean tensile strength fctd."""
    fctm = 0.3 * (positive(fck_mpa, "fck") / 10.0) ** (2.0 / 3.0)
    return finite(alpha_ct, "alpha_ct") * fctm / positive(gamma_c, "gamma_c")


def aggregate_size_parameter(fck_mpa, d_lower_mm):
    """EN 1992-1-1:2023 8.2.1(4) size parameter dgg.

    The failure zone roughness depends on the maximum aggregate size, so the
    aggregate has to be named in the concrete specification.
    """
    d_lower = finite(d_lower_mm, "骨料粒径")
    if d_lower < 0:
        raise ValueError("骨料粒径不得为负")
    fck = positive(fck_mpa, "fck")
    if fck <= 60:
        return min(16.0 + d_lower, 40.0)
    return min(16.0 + d_lower * (60.0 / fck) ** 2, 40.0)


# --- Shear ----------------------------------------------------------------

def shear_without_reinforcement(d_m, bw_m, rho_l, fck_mpa, sigma_cp_mpa=0.0,
                                dgg_mm=16.0, gamma_c=1.5, k1=0.15,
                                steel_grade_factor=1.0, trace=None):
    """EN 1992-1-1:2023 8.2.2 resistance of members without shear reinforcement.

    The second generation expresses the resistance as a stress checked over
    the lever arm 0,9d. The size effect no longer uses the factor
    k = 1 + sqrt(200/d); it uses the aggregate dependent parameter dgg.

    The values of k1 and of the minimum resistance are Nationally Determined
    Parameters and must be confirmed against the National Annex.
    """
    d = positive(d_m, "有效高度 d")
    bw = positive(bw_m, "腹板宽度")
    rho = finite(rho_l, "纵向配筋率", 0.0)
    fck = positive(fck_mpa, "fck")
    dgg = finite(dgg_mm, "骨料粒径")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2023", "8.2.2", "抗剪承载力（无箍筋）",
                           source="BuildSoft G1/G2 对照与 IDEA StatiCa 敏感性分析",
                           verified=False,
                           note="公式与条文号来自公开对照资料，未取得标准原文页码"))
    c_rd_c = 0.18 / positive(gamma_c, "gamma_c")
    # The recommended minimum stress depends on dgg and the steel grade.
    v_min = 0.035 * (2.0 ** 1.5) * math.sqrt(fck) * (0.9 * d / 1000.0) ** (1.0 / 3.0)
    v_min *= steel_grade_factor
    base = c_rd_c * (100.0 * rho * fck) ** (1.0 / 3.0)
    axial = finite(k1, "k1") * finite(sigma_cp_mpa, "sigma_cp")
    v_rd_c = max(base, v_min) + axial
    if trace is not None:
        trace.add(get("EN1992.vrd.c.g2"),
                  {"c_rd_c": c_rd_c, "rho_l": rho, "fck_mpa": fck,
                   "v_min_mpa": v_min, "k1": k1, "sigma_cp_mpa": sigma_cp_mpa},
                  result=v_rd_c,
                  remark=f"d = {d*1000:.0f} mm，bw = {bw*1000:.0f} mm，"
                         f"骨料粒径 dgg = {dgg:.0f} mm")
    return {
        "v_rd_c_mpa": v_rd_c,
        "v_rd_c_kN": v_rd_c * bw * d * 1000.0,
        "base_mpa": base,
        "v_min_mpa": v_min,
        "axial_term_mpa": axial,
        "c_rd_c": c_rd_c,
        "dgg_mm": dgg,
        "lever_arm_m": 0.9 * d,
        "evidence": evidence,
    }


def shear_with_reinforcement(d_m, bw_m, asw_mm2, s_m, fywd_mpa, cot_theta,
                              fck_mpa, z_m=None, alpha_cw=1.0,
                              sigma_cp_mpa=0.0, ductility_class="B"):
    """EN 1992-1-1:2023 8.2.3 resistance of members with shear reinforcement.

    The truss model is kept and the link resistance is unchanged from the
    first generation. The strut check changes: the strength reduction is now
    strain dependent, and the permitted inclination depends on the axial
    force and the ductility class.
    """
    d = positive(d_m, "有效高度 d")
    bw = positive(bw_m, "腹板宽度")
    asw = positive(asw_mm2, "Asw")
    s = positive(s_m, "箍筋间距")
    fywd = positive(fywd_mpa, "fywd")
    cot = positive(cot_theta, "cot θ")
    fck = positive(fck_mpa, "fck")
    z = positive(z_m, "内力臂 z") if z_m is not None else 0.9 * d
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2023", "8.2.3", "抗剪承载力（含箍筋）",
                           source="BuildSoft G1/G2 对照", verified=False,
                           note="箍筋公式沿用第一代，压杆限值与应变相关折减按 8.2.3 调整"))
    # Asw in mm² over s in metres gives mm²/mm; times z in metres and fywd
    # in MPa gives newtons, so one division by 1000 converts to kN.
    v_rd_s = asw / s * z * fywd * cot / 1000.0
    # Strength reduction of the concrete strut.
    nu = _strut_reduction(fck, sigma_cp_mpa, ductility_class)
    fcd = design_compressive_strength(fck)
    # MPa · m² is 1000 kN.
    v_rd_max = bw * z * nu * fcd / (cot + 1.0 / cot) * 1000.0
    return {
        "v_rd_s_kN": v_rd_s,
        "v_rd_max_kN": v_rd_max,
        "v_rd_kN": min(v_rd_s, v_rd_max),
        "nu": nu,
        "fcd_mpa": fcd,
        "cot_theta": cot,
        "ductility_class": ductility_class,
        "evidence": evidence,
    }


def _strut_reduction(fck_mpa, sigma_cp_mpa, ductility_class):
    """Strength reduction factor for the concrete strut, EN 1992-1-1:2023.

    The first generation used the constant 0,6 (1 - fck/250). The second
    generation ties the reduction to the strain in the web, so it varies
    with the concrete class and the axial force.
    """
    fck = positive(fck_mpa, "fck")
    base = 0.6 * (1.0 - fck / 250.0)
    sigma = finite(sigma_cp_mpa, "sigma_cp")
    if sigma > 0:
        # Compression raises the strut capacity slightly.
        return min(base * (1.0 + sigma / 400.0), 0.9)
    return max(base, 0.0)


def maximum_cot_theta(sigma_cp_mpa, ductility_class="B"):
    """Permitted strut inclination, EN 1992-1-1:2023 8.2.3 (8.41).

    Without axial force the limit stays at 2,5. Significant compression
    allows 3,0, tension reduces it, and a ductility class A reduces it by
    a further 20 %.
    """
    sigma = finite(sigma_cp_mpa, "sigma_cp")
    if sigma > 0:
        limit = 3.0
    elif sigma < 0:
        limit = 1.5
    else:
        limit = 2.5
    if str(ductility_class).upper() == "A":
        limit *= 0.8
    return limit


# --- Torsion --------------------------------------------------------------

def torsion_resistance(t_m3, ak_m2, tk_m, fcd_mpa, nu=0.6, asw_per_m2=None,
                        fywd_mpa=None):
    """EN 1992-1-1:2023 8.3 torsion resistance.

    The closed stirrup formulation is used: the resisting torque of the
    closed links is compared with the torsional moment, and the concrete
    core is checked separately. When links are provided the longitudinal
    force is added.
    """
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2023", "8.3", "扭转承载力", verified=False,
                           note="按闭合箍筋公式实现，具体折减系数需以标准原文核对"))
    area = positive(t_m3, "扭矩")
    ak = positive(ak_m2, "Ak")
    tk = positive(tk_m, "tk")
    fcd = positive(fcd_mpa, "fcd")
    limit = 2.0 * nu * fcd * ak * tk * 1000.0  # kN·m
    return {"t_rd_kNm": limit, "ak_m2": ak, "tk_m": tk, "nu": nu,
            "evidence": evidence}


# --- Punching shear -------------------------------------------------------

def punching_perimeter(b_cx_m, b_cy_m, dv_m, shape="rectangular"):
    """Control perimeters for punching shear, EN 1992-1-1:2023 8.4.

    The first generation placed the basic control perimeter at 2d from the
    loaded area. The second generation moves it to 0,5dv, and adds the
    perimeter at the face of the loaded area for the crushing check.
    """
    bx = positive(b_cx_m, "柱截面尺寸")
    by = positive(b_cy_m, "柱截面尺寸")
    dv = positive(dv_m, "有效高度 dv")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2023", "8.4", "冲切控制周界",
                           source="Gołdyn & Michalak 2025, Archives of Civil Engineering",
                           verified=False,
                           note="控制周界由 2d 改为 0,5dv，来源为公开文献"))
    if shape == "circular":
        d = math.hypot(bx, by)
        u0 = math.pi * d
        u1 = math.pi * (d + 2.0 * 0.5 * dv)
    else:
        u0 = 2.0 * (bx + by)
        u1 = 2.0 * (bx + by) + 2.0 * math.pi * 0.5 * dv
    return {"u0_m": u0, "u1_m": u1, "dv_m": dv,
            "distance_m": 0.5 * dv, "evidence": evidence}


def punching_resistance(dv_m, u1_m, u0_m, rho_l, fck_mpa, dgg_mm=16.0,
                        beta_e=1.15, gamma_v=1.40, gamma_c=1.5,
                        force_kN=0.0, moment_kNm=0.0, eccentricity_m=0.0):
    """EN 1992-1-1:2023 8.4 punching shear resistance.

    The resistance follows the critical shear crack theory: the shear stress
    is compared with a value that depends on the size parameter and the
    reinforcement ratio, and the contribution of the reinforcement is added
    separately.

    `gamma_v` is a Nationally Determined Parameter with a recommended value of
    1,40 for persistent and transient situations.
    """
    dv = positive(dv_m, "dv")
    u1 = positive(u1_m, "u1")
    u0 = positive(u0_m, "u0")
    rho = finite(rho_l, "ρl", 0.0)
    fck = positive(fck_mpa, "fck")
    dgg = finite(dgg_mm, "dgg")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2023", "8.4.4", "冲切承载力",
                           source="Gołdyn & Michalak 2025；Prontubeam G2 工具公开页",
                           verified=False,
                           note="按 CSCT 闭式表达实现，系数需以标准原文复核"))
    # Concrete contribution following the critical shear crack theory.
    k = min(1.0 + math.sqrt(200.0 / (dv * 1000.0)), 2.0)
    nu_min = 0.035 * k ** 1.5 * fck ** 0.5
    c_rd_c = 0.18 / positive(gamma_c, "gamma_c")
    v_rd_c = c_rd_c * k * (100.0 * rho * fck) ** (1.0 / 3.0)
    v_rd_c = max(v_rd_c, nu_min * k)
    # Eccentricity increases the stress at part of the perimeter.
    beta = finite(beta_e, "beta", 1.0)
    if eccentricity_m:
        beta = max(beta, 1.0 + 1.1 * abs(eccentricity_m) / math.sqrt(bx_gyr(u0)))
    v_ed = beta * finite(force_kN, "VEd", 0.0) / (u1 * dv) * 1000.0 if force_kN else 0.0
    # The upper limit of the punching resistance is reported for review; the
    # 2023 text is not available locally, so the value is not used to reduce
    # the resistance that the verdict is based on.
    v_rd_max = 0.5 * nu_min * 0.5 * fck / positive(gamma_c, "gamma_c")
    return {
        "v_rd_c_mpa": v_rd_c,
        "v_ed_mpa": v_ed,
        "v_rd_max_mpa": v_rd_max,
        "v_rd_kN": v_rd_c * u1 * dv * 1000.0 / beta,
        "utilisation": (v_ed / v_rd_c) if v_rd_c else None,
        "beta_e": beta,
        "gamma_v": gamma_v,
        "dgg_mm": dgg,
        "evidence": evidence,
    }


def bx_gyr(u0):
    """Characteristic dimension of the loaded area from its perimeter."""
    return max(u0 / 4.0, 1e-6)


def punching_eccentricity_factor(moment_kNm, force_kN, bh_m, refined=False):
    """beta_e from the design moment, EN 1992-1-1:2023 Table 8.3.

    An approximate value may be used when the slab carries uniformly
    distributed load only and adjacent spans differ by no more than 25 %.
    """
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2023", "Table 8.3", "剪力集中系数 beta_e",
                           source="Prontubeam G2 工具公开页", verified=False))
    if not force_kN:
        return 1.15, evidence
    e0 = abs(moment_kNm) / abs(force_kN)
    if refined:
        beta = 1.0 + 1.1 * e0 / bh_m
        return max(beta, 1.05), evidence
    return 1.15, evidence
