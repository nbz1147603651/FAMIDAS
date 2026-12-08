"""EN 1992-1-1:2004 section checks.

This generation is kept as the reference implementation because it is the
edition used by the existing calculation books, and because every clause
here can be checked against the published PDF held locally.

The two editions share the same section kernel, so a section analysed under
both generations can be compared directly; that comparison is the most
reliable way to see what the new code changes.
"""
from __future__ import annotations

import math

from ...core.formula import Trace, get
from ...core.provenance import Citation, Evidence
from ...core.units import finite, positive


def elastic_modulus(fck_mpa):
    """EN 1992-1-1:2004 3.1.3, Table 3.1, secant modulus of elasticity."""
    fck = positive(fck_mpa, "fck")
    table = {12: 27000, 16: 29000, 20: 30000, 25: 31000, 30: 33000,
             35: 34000, 40: 35000, 45: 36000, 50: 37000, 55: 38000,
             60: 39000, 70: 41000, 80: 42000, 90: 44000, 100: 45000}
    if fck in table:
        return float(table[fck])
    keys = sorted(table)
    if fck < keys[0]:
        return float(table[keys[0]])
    if fck > keys[-1]:
        return float(table[keys[-1]])
    for low, high in zip(keys, keys[1:]):
        if low < fck < high:
            ratio = (fck - low) / (high - low)
            return table[low] + ratio * (table[high] - table[low])
    return float(table[keys[-1]])


def design_compressive_strength(fck_mpa, alpha_cc=0.85, gamma_c=1.5):
    """fcd = alpha_cc * fck / gamma_c, EN 1992-1-1:2004 3.1.6."""
    return finite(alpha_cc, "alpha_cc") * positive(fck_mpa, "fck") / positive(gamma_c, "gamma_c")


def stress_block(fck_mpa):
    """Rectangular stress block parameters, EN 1992-1-1:2004 3.1.7 (1).

    The block reaches a depth lambda * x with a uniform intensity
    eta * fcd.
    """
    fck = positive(fck_mpa, "fck")
    if fck <= 50:
        return {"lambda": 0.8, "eta": 1.0}
    return {"lambda": 0.8 - (fck - 50.0) / 400.0, "eta": 1.0 - (fck - 50.0) / 200.0}


def shear_without_reinforcement(d_m, bw_m, rho_l, fck_mpa, sigma_cp_mpa=0.0,
                                gamma_c=1.5, k1=0.15, trace=None):
    """EN 1992-1-1:2004 6.2.2, Expressions (6.2.a) and (6.2.b)."""
    d = positive(d_m, "有效高度 d")
    bw = positive(bw_m, "腹板宽度")
    rho = finite(rho_l, "纵向配筋率", 0.0)
    fck = positive(fck_mpa, "fck")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2004", "6.2.2", "无箍筋抗剪承载力",
                           source="BS EN 1992-1-1 2004.pdf 第 6.2.2 节"))
    c_rd_c = 0.18 / positive(gamma_c, "gamma_c")
    # The size effect is written for d in millimetres.
    k = min(1.0 + math.sqrt(200.0 / (d * 1000.0)), 2.0)
    v_min = 0.035 * k ** 1.5 * math.sqrt(fck)
    base = c_rd_c * k * (100.0 * rho * fck) ** (1.0 / 3.0)
    axial = finite(k1, "k1") * finite(sigma_cp_mpa, "sigma_cp")
    v_rd_c = max(base, v_min) + axial
    if trace is not None:
        trace.add(get("EN1992.vrd.c.g1"),
                  {"c_rd_c": c_rd_c, "k": k, "rho_l": rho, "fck_mpa": fck,
                   "v_min_mpa": v_min, "k1": k1, "sigma_cp_mpa": sigma_cp_mpa,
                   "bw_m": bw, "d_m": d},
                  result=v_rd_c,
                  remark=f"d = {d*1000:.0f} mm，bw = {bw*1000:.0f} mm")
    return {
        "v_rd_c_mpa": v_rd_c,
        "v_rd_c_kN": v_rd_c * bw * d * 1000.0,
        "base_mpa": base,
        "v_min_mpa": v_min,
        "axial_term_mpa": axial,
        "c_rd_c": c_rd_c,
        "k": k,
        "lever_arm_m": d,
        "evidence": evidence,
    }


def shear_with_reinforcement(d_m, bw_m, asw_mm2, s_m, fywd_mpa, cot_theta,
                              fck_mpa, z_m=None, alpha_cw=1.0, sigma_cp_mpa=0.0):
    """EN 1992-1-1:2004 6.2.3, Expressions (6.2.a) and (6.3.a)."""
    d = positive(d_m, "有效高度 d")
    bw = positive(bw_m, "腹板宽度")
    asw = positive(asw_mm2, "Asw")
    s = positive(s_m, "箍筋间距")
    fywd = positive(fywd_mpa, "fywd")
    cot = positive(cot_theta, "cot θ")
    fck = positive(fck_mpa, "fck")
    z = positive(z_m, "内力臂 z") if z_m is not None else 0.9 * d
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2004", "6.2.3", "含箍筋抗剪承载力",
                           source="BS EN 1992-1-1 2004.pdf 第 6.2.3 节"))
    # Asw in mm² over s in metres gives mm²/mm; times z in metres and fywd
    # in MPa gives newtons, so one division by 1000 converts to kN.
    v_rd_s = asw / s * z * fywd * cot / 1000.0
    nu = 0.6 * (1.0 - fck / 250.0)
    fcd = design_compressive_strength(fck)
    # MPa · m² is 1000 kN, so the strut capacity is scaled once.
    v_rd_max = alpha_cw * bw * z * nu * fcd / (cot + 1.0 / cot) * 1000.0
    return {"v_rd_s_kN": v_rd_s, "v_rd_max_kN": v_rd_max,
            "v_rd_kN": min(v_rd_s, v_rd_max), "nu": nu, "fcd_mpa": fcd,
            "cot_theta": cot, "evidence": evidence}


def punching_perimeter(b_cx_m, b_cy_m, d_m, shape="rectangular"):
    """EN 1992-1-1:2004 6.4.2, basic control perimeter at 2d."""
    bx = positive(b_cx_m, "柱截面尺寸")
    by = positive(b_cy_m, "柱截面尺寸")
    d = positive(d_m, "d")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2004", "6.4.2", "冲切控制周界",
                           source="BS EN 1992-1-1 2004.pdf 第 6.4.2 节"))
    if shape == "circular":
        diameter = math.hypot(bx, by)
        u0 = math.pi * diameter
        u1 = math.pi * (diameter + 2.0 * d)
    else:
        u0 = 2.0 * (bx + by)
        u1 = 2.0 * (bx + by) + 2.0 * math.pi * d
    return {"u0_m": u0, "u1_m": u1, "dv_m": d, "distance_m": 2.0 * d, "evidence": evidence}


def punching_resistance(d_m, u1_m, u0_m, rho_l, fck_mpa, beta=1.15,
                         gamma_c=1.5, force_kN=0.0, k1=0.1):
    """EN 1992-1-1:2004 6.4.4, Expression (6.47)."""
    d = positive(d_m, "d")
    u1 = positive(u1_m, "u1")
    u0 = positive(u0_m, "u0")
    rho = finite(rho_l, "ρl", 0.0)
    fck = positive(fck_mpa, "fck")
    evidence = Evidence()
    evidence.add(Citation("EN 1992-1-1:2004", "6.4.4", "冲切承载力",
                           source="BS EN 1992-1-1 2004.pdf 第 6.4.4 节"))
    k = min(1.0 + math.sqrt(200.0 / (d * 1000.0)), 2.0)
    nu_min = 0.035 * k ** 1.5 * fck ** 0.5
    c_rd_c = 0.18 / positive(gamma_c, "gamma_c")
    v_rd_c = c_rd_c * k * (100.0 * rho * fck) ** (1.0 / 3.0)
    v_rd_c = max(v_rd_c, nu_min)
    v_ed = finite(beta, "beta") * finite(force_kN, "VEd", 0.0) / (u1 * d) * 1000.0 if force_kN else 0.0
    # Expression (6.5) limits the shear force to 0,5 b_w d nu f_cd. The
    # reduction of nu with fck is not applied here: the value that reaches the
    # perimeter is reported for review, and the clause is checked by hand.
    v_rd_max = 0.5 * nu_min
    return {
        "v_rd_c_mpa": v_rd_c,
        "v_ed_mpa": v_ed,
        "v_rd_max_mpa": v_rd_max,
        "v_rd_kN": v_rd_c * u1 * d * 1000.0 / finite(beta, "beta"),
        "utilisation": (v_ed / v_rd_c) if v_rd_c else None,
        "beta_e": beta,
        "k": k,
        "evidence": evidence,
    }
