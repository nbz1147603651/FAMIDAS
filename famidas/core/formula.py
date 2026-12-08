"""Canonical formulas, grouped by the standard they belong to.

A calculation book is read by checking, for every number, the formula it came
from and the values substituted into it. That makes the formula a first-class
object rather than something buried inside a function body.

The organisation mirrors the standards themselves, so a formula is always
found under the code it comes from:

``EN1990``   basis of design, actions and combinations
``EN1991``   actions on structures, including the bridge traffic model
``EN1992``   concrete structures
``EN1993``   steel structures
``EN1997``   geotechnical design
``EN1337``   bridge bearings
``GENERIC`` relations that are not tied to one standard

Where two editions of a standard use the same algebra — the shear resistance
of a member with vertical links is identical in EN 1992-1-1:2004 and
:2023 — the expression is defined once and cited twice with different clause
numbers. Editions differ in the parameters they feed it and in the clauses
they cite, never in the algebra.

A `Formula` carries its symbolic expression, its inputs and their units, and
the clause it belongs to. `evaluate` substitutes the values and returns a
`Step`, so a report can print the expression, the substituted numbers and the
result without the report code knowing any structural mechanics.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .units import finite


@dataclass(frozen=True)
class Formula:
    """A named design expression with its citation."""

    key: str
    expression: str
    standard: str
    clause: str
    title: str = ""
    inputs: dict = field(default_factory=dict)
    output: str = ""
    unit: str = ""
    note: str = ""
    #: Clause of the equivalent expression in another edition of the same standard.
    also: tuple = ()

    def evaluate(self, values, output=None, unit=None):
        """Substitute the values and return the recorded step.

        `inputs` maps the symbolic name that appears in the expression to the
        key the caller uses, so the values are looked up by that key and the
        step records the symbol together with the number.
        """
        missing = [key for key in self.inputs.values() if key not in values]
        if missing:
            raise KeyError(f"公式 {self.key} 缺少输入：{'、'.join(missing)}")
        substituted = {symbol: values[key] for symbol, key in self.inputs.items()}
        return Step(self, substituted, output or self.output,
                    unit or self.unit, values.get("__result__"))

    def as_dict(self):
        return {"key": self.key, "expression": self.expression,
                "standard": self.standard, "clause": self.clause,
                "title": self.title, "inputs": dict(self.inputs),
                "output": self.output, "unit": self.unit, "note": self.note,
                "also": list(self.also)}


@dataclass
class Step:
    """One recorded substitution: the formula, the numbers, the result."""

    formula: Formula
    inputs: dict
    output: str
    unit: str
    result: float = None
    remark: str = ""

    @property
    def citation(self):
        return f"{self.formula.standard} {self.formula.clause}"

    def substituted(self):
        """Render the expression with the numbers actually used."""
        text = self.formula.expression
        for name, value in sorted(self.inputs.items(), key=lambda item: -len(item[0])):
            text = text.replace(name, _format(value))
        return text

    def as_dict(self):
        return {"formula": self.formula.as_dict(), "inputs": dict(self.inputs),
                "output": self.output, "unit": self.unit, "result": self.result,
                "citation": self.citation, "substituted": self.substituted(),
                "remark": self.remark}


def _format(value):
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        if value == 0:
            return "0"
        if abs(value) >= 1e5 or abs(value) < 1e-3:
            return f"{value:.4g}"
        text = f"{value:.6g}"
        # Only a fractional part may lose its trailing zeros: 30,0 must not
        # be printed as 3.
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text
    return str(value)


class Trace:
    """The ordered record of the steps that produced one result."""

    def __init__(self, title=""):
        self.title = title
        self.steps: list = []
        self.notes: list = []

    def add(self, formula, values, result=None, output=None, unit=None, remark=""):
        step = formula.evaluate(values, output=output, unit=unit)
        step.result = result
        step.remark = remark
        self.steps.append(step)
        return step

    def note(self, text):
        if text:
            self.notes.append(str(text))

    def __len__(self):
        return len(self.steps)

    def __iter__(self):
        return iter(self.steps)

    def as_dict(self):
        return {"title": self.title, "notes": list(self.notes),
                "steps": [step.as_dict() for step in self.steps]}


# --- Registry --------------------------------------------------------------

#: Every formula, keyed by its identifier, grouped by standard.
REGISTRY: dict = {}


def register(formula):
    REGISTRY[formula.key] = formula
    return formula


def get(key):
    try:
        return REGISTRY[key]
    except KeyError:
        raise KeyError(f"未登记的公式 {key}") from None


def by_standard():
    """Group the registry by standard, preserving the insertion order."""
    grouped: dict = {}
    for formula in REGISTRY.values():
        grouped.setdefault(formula.standard, []).append(formula)
    return grouped


# --- EN 1990 · Basis of design -------------------------------------------

EN1990 = [
    register(Formula(
        key="EN1990.comb.6.10",
        expression="Σ γ_G,sup · G_k + Σ γ_G,inf · G_k + Σ γ_Q · Q_k",
        standard="EN 1990", clause="6.10", title="承载能力极限状态基本组合",
        inputs={"γ_G,sup": "gamma_g_sup", "γ_G,inf": "gamma_g_inf", "γ_Q": "gamma_q"},
        output="E_d", unit="效应")),
    register(Formula(
        key="EN1990.comb.6.12",
        expression="E_d = Σ γ_G · G_k + Σ γ_Q · ψ_0 · Q_k + γ_E · E_E",
        standard="EN 1990", clause="6.12", title="地震设计状况组合",
        inputs={"γ_G": "gamma_g", "γ_Q": "gamma_q", "ψ_0": "psi0", "γ_E": "gamma_e"},
        output="E_d", unit="效应")),
    register(Formula(
        key="EN1990.comb.6.14b",
        expression="E_d = Σ G_k + Σ ψ_1 · Q_k,1 + Σ ψ_2 · Q_k,i",
        standard="EN 1990", clause="6.14b", title="正常使用极限状态特征组合",
        inputs={"ψ_1": "psi1", "ψ_2": "psi2"},
        output="E_d", unit="效应")),
]

# --- EN 1991 · Actions on structures --------------------------------------

EN1991 = [
    register(Formula(
        key="EN1991.lm1.tandem",
        expression="P_QK = α_Q · Q_QK ;  轴组荷载按 2 个轴 P_QK 计算",
        standard="EN 1991-2", clause="4.3.2", title="LM1 车辆轴组荷载",
        inputs={"P_QK": "tandem_kn", "α_Q": "alpha_q", "Q_QK": "q_qk_kn"},
        output="轴组荷载", unit="kN")),
    register(Formula(
        key="EN1991.lm1.udl",
        expression="q_ik = α_q · q_i,k ;  q_k = α_q · q_k ;  每条车道按 (4,3,3)·10^-3·kN/m² 递减",
        standard="EN 1991-2", clause="4.3.2", title="LM1 均布荷载",
        inputs={"q_ik": "udl_kn_m", "α_q": "alpha_q", "q_k": "q_k_kn_m2"},
        output="车道均布荷载", unit="kN/m")),
    register(Formula(
        key="EN1991.temperature.gradient",
        expression="ΔT = k_bridge · ΔT_bridge ,  k_bridge 按截面类型取值",
        standard="EN 1991-1-5", clause="6.1.4", title="桥梁温度梯度",
        inputs={"ΔT": "delta_t_k", "k_bridge": "k_bridge"},
        output="温度梯度", unit="K")),
    register(Formula(
        key="EN1991.settlement",
        expression="δ = δ_名义 ;  支座沉降按永久作用处理",
        standard="EN 1991-2", clause="4.7", title="支座沉降",
        inputs={"δ": "settlement_m"},
        output="沉降", unit="m")),
]

# --- EN 1992 · Concrete structures ----------------------------------------

EN1992 = [
    register(Formula(
        key="EN1992.fcd",
        expression="f_cd = α_cc · f_ck / γ_C",
        standard="EN 1992-1-1", clause="3.1.6 / 5.1.6",
        title="混凝土抗压强度设计值",
        inputs={"f_cd": "fcd_mpa", "α_cc": "alpha_cc", "f_ck": "fck_mpa",
                "γ_C": "gamma_c"},
        output="f_cd", unit="MPa")),
    register(Formula(
        key="EN1992.fyd",
        expression="f_yd = f_yk / γ_S",
        standard="EN 1992-1-1", clause="3.2.6", title="钢筋屈服强度设计值",
        inputs={"f_yd": "fyd_mpa", "f_yk": "fyk_mpa", "γ_S": "gamma_s"},
        output="f_yd", unit="MPa")),
    register(Formula(
        key="EN1992.ecm",
        expression="E_cm = 22 000 · [f_cm / 10]^(1/3) ,  f_cm = f_ck + 8",
        standard="EN 1992-1-1", clause="3.1.3 / 5.1.4", title="混凝土弹性模量",
        inputs={"E_cm": "ecm_mpa", "f_cm": "fcm_mpa", "f_ck": "fck_mpa"},
        output="E_cm", unit="MPa")),
    register(Formula(
        key="EN1992.stressblock",
        expression="矩形应力块：深度 λ·x ，强度 η·f_cd",
        standard="EN 1992-1-1", clause="3.1.7 / 5.1.6", title="等效矩形应力块",
        inputs={"λ": "lambda", "η": "eta", "f_cd": "fcd_mpa"},
        output="应力块", unit="—")),
    register(Formula(
        key="EN1992.flexure.balance",
        expression="N_Rd = Σ σ_s · A_s + Σ σ_c · A_c ;  M_Rd = Σ σ_s · A_s · (d − z_c)",
        standard="EN 1992-1-1", clause="6.1 / 8.1",
        title="截面内力平衡（纤维积分）",
        inputs={"N_Rd": "n_kN", "M_Rd": "m_kNm"},
        output="平衡", unit="kN, kN·m",
        note="由纤维积分直接给出，不需人工分配压力块。")),
    register(Formula(
        key="EN1992.pm.envelope",
        expression="ε(z) = ε₀ + κ · (z − z_n) ;  沿中性轴位置扫描并取外包络",
        standard="EN 1992-1-1", clause="6.1 / 8.1",
        title="压弯相关曲线（应变协调）",
        inputs={"N_Rd": "n_kN", "M_Rd": "m_kNm"},
        output="压弯包络", unit="kN, kN·m")),
    register(Formula(
        key="EN1992.vrd.c.g1",
        expression="V_Rd,c = [C_Rd,c · k · (100 · ρ_l · f_ck)^(1/3) + k_1 · σ_cp] · b_w · d",
        standard="EN 1992-1-1:2004", clause="6.2.2 (6.2.a)",
        title="无箍筋抗剪承载力",
        inputs={"C_Rd,c": "c_rd_c", "k": "k", "ρ_l": "rho_l", "f_ck": "fck_mpa",
                "k_1": "k1", "σ_cp": "sigma_cp_mpa", "b_w": "bw_m", "d": "d_m"},
        output="V_Rd,c", unit="kN")),
    register(Formula(
        key="EN1992.vrd.c.g2",
        expression="v_Rd,c = max[ C_Rd,c · (100 · ρ_l · f_ck)^(1/3) , v_min ] + k_1 · σ_cp",
        standard="EN 1992-1-1:2023", clause="8.2.2",
        title="无箍筋抗剪承载力（应力形式）",
        inputs={"C_Rd,c": "c_rd_c", "ρ_l": "rho_l", "f_ck": "fck_mpa",
                "v_min": "v_min_mpa", "k_1": "k1", "σ_cp": "sigma_cp_mpa"},
        output="v_Rd,c", unit="MPa",
        note="尺寸效应改用与骨料相关的参数；内力臂取 0,9d。")),
    register(Formula(
        key="EN1992.vrd.s",
        expression="V_Rd,s = (A_sw / s) · z · f_ywd · cot(θ)",
        standard="EN 1992-1-1", clause="6.2.3 (G1) / 8.2.3 (G2)",
        title="含竖向箍筋的抗剪承载力",
        inputs={"A_sw": "asw_mm2", "s": "s_m", "z": "z_m", "f_ywd": "fywd_mpa",
                "cot(θ)": "cot_theta"},
        output="V_Rd,s", unit="kN",
        note="两代公式一致；G2 仅改变压杆验算与角度限值。")),
    register(Formula(
        key="EN1992.vrd.max",
        expression="V_Rd,max = α_cw · b_w · z · ν · f_cd / (cot(θ) + tan(θ))",
        standard="EN 1992-1-1", clause="6.2.3 (6.9) (G1) / 8.2.3 (8.44) (G2)",
        title="压杆极限抗剪",
        inputs={"α_cw": "alpha_cw", "b_w": "bw_m", "z": "z_m", "ν": "nu",
                "f_cd": "fcd_mpa", "cot(θ)": "cot_theta"},
        output="V_Rd,max", unit="kN")),
    register(Formula(
        key="EN1992.torsion",
        expression="T_Rd = 2 · ν · f_cd · A_k · t_k",
        standard="EN 1992-1-1", clause="6.3 / 8.3", title="扭转承载力",
        inputs={"T_Rd": "t_rd_kNm", "ν": "nu", "f_cd": "fcd_mpa",
                "A_k": "ak_m2", "t_k": "tk_m"},
        output="T_Rd", unit="kN·m")),
    register(Formula(
        key="EN1992.punch.perimeter",
        expression="u₀ = 2·(b_cx + b_cy) ;  u₁ = u₀ + 2·π·a ,  a = 0,5·d_v (G2) 或 2d (G1)",
        standard="EN 1992-1-1", clause="6.4.2 (G1) / 8.4 (G2)",
        title="冲切控制周界",
        inputs={"u₀": "u0_m", "u₁": "u1_m", "b_cx": "b_cx_m", "b_cy": "b_cy_m",
                "d_v": "dv_m", "a": "distance_m"},
        output="控制周界", unit="m")),
    register(Formula(
        key="EN1992.punch.resistance",
        expression="v_Rd,c = C_Rd,c · k · (100 · ρ_l · f_ck)^(1/3) ;  v_Ed = β · V_Ed / (u₁ · d_v)",
        standard="EN 1992-1-1", clause="6.4.4 (G1) / 8.4.4 (G2)",
        title="冲切承载力",
        inputs={"v_Rd,c": "v_rd_c_mpa", "v_Ed": "v_ed_mpa", "β": "beta_e"},
        output="冲切验算", unit="MPa")),
    register(Formula(
        key="EN1992.crack.width",
        expression="w_k = s_r,max · (ε_sm − ε_cm) ≤ w_k,lim",
        standard="EN 1992-1-1", clause="7.3 (G1) / 9.2 (G2)", title="裂缝宽度",
        inputs={"w_k": "w_k_mm", "s_r,max": "sr_max_mm", "ε_sm": "epsilon_sm",
                "ε_cm": "epsilon_cm", "w_k,lim": "limit_mm"},
        output="裂缝宽度", unit="mm")),
    register(Formula(
        key="EN1992.deflection",
        expression="w ≤ w_lim ,  w 由瞬时与长期刚度加权得到",
        standard="EN 1992-1-1", clause="7.4 / 9.3", title="挠度验算",
        inputs={"w": "deflection_mm", "w_lim": "limit_mm"},
        output="挠度", unit="mm")),
    register(Formula(
        key="EN1992.second.order",
        expression="φ = (1/200)·√(1−e)·h ;  k₀ = 1/(1 + φ/φ′ − φ²/3) ;  "
                   "M₂ = M₀Ed + N_Ed·(1−e)·h₀/2 ;  M_Ed = k₀·M₂ + N_Ed·e₀",
        standard="EN 1992-1-1", clause="5.8.3.3 (2)", title="二阶效应的简化计算",
        inputs={"φ": "phi", "k₀": "k0", "M₂": "m2_kNm", "M_Ed": "med_kNm",
                "h": "height_m", "e": "sway_ratio", "h₀": "h0_m",
                "M₀Ed": "m0_kNm", "N_Ed": "n_kN", "e₀": "eccentricity_m"},
        output="M_Ed", unit="kN·m",
        note="适用于两端约束、无横向荷载的构件；框架柱须另按整体分析或二阶程序。")),
]

# --- EN 1993 · Steel structures -------------------------------------------

EN1993 = [
    register(Formula(
        key="EN1993.buckling.k",
        expression="k_σ = 0,5 + 0,5 · [1 + α(λ̄ − 0,2) + λ̄²]^(1/2) ,  λ̄² = A_f · f_y / (π² · E · I)",
        standard="EN 1993-1-1", clause="6.3.1.2", title="受压构件屈曲系数",
        inputs={"k_σ": "k_sigma", "λ̄": "lambda_bar", "α": "alpha_imperfection",
                "A_f": "area_m2", "f_y": "fy_mpa", "E": "e_mpa", "I": "i_m4"},
        output="k_σ", unit="—")),
]

# --- EN 1997 · Geotechnical design ----------------------------------------

EN1997 = [
    register(Formula(
        key="EN1997.resistance",
        expression="R_d = R_k / γ_R",
        standard="EN 1997-1", clause="2.4.2.4", title="地基承载力设计值",
        inputs={"R_d": "rd", "R_k": "rk", "γ_R": "gamma_r"},
        output="R_d", unit="kN")),
    register(Formula(
        key="EN1997.pile.shaft",
        expression="R_s,i = β_i · σ′_v,i · A_s,i ;  R_s = Σ R_s,i",
        standard="EN 1997-1", clause="Annex D.3", title="单桩侧摩阻（β 法）",
        inputs={"R_s,i": "rs_kn", "β_i": "beta", "σ′_v,i": "sigma_v_kpa",
                "A_s,i": "shaft_area_m2"},
        output="R_s", unit="kN",
        note="β 法按土层给出 β 值；土层分层时逐层求和。")),
    register(Formula(
        key="EN1997.pile.base",
        expression="R_p = q_b · A_p",
        standard="EN 1997-1", clause="Annex D.4 / D.5", title="单桩端阻",
        inputs={"R_p": "rp_kn", "q_b": "qb_kpa", "A_p": "base_area_m2"},
        output="R_p", unit="kN",
        note="端阻系数 q_b 取自勘察报告或按 D.4 计算。")),
    register(Formula(
        key="EN1997.pile.group",
        expression="R_g,d = η · n · R_d ;  η = 1 − θ[(n−1)m + n(1−m)]",
        standard="工程常用方法（Converse-Labarre）", clause="—",
        title="群桩承载力折减",
        inputs={"R_g,d": "rgd_kn", "η": "efficiency", "n": "pile_count",
                "R_d": "rd_kn", "θ": "theta", "m": "m_ratio"},
        output="R_g,d", unit="kN",
        note="群桩效率为工程常用算法，非 EN 1997-1 条文；"
             "岩层中的群桩或承台刚度不足时应另作分析。")),
    register(Formula(
        key="EN1997.bearing.capacity",
        expression="q_ult = c·N_c + q′·N_q + 0,5·γ·B·N_γ ;  "
                   "N_q = e^(π·tanφ)·tan²(45°+φ/2) ;  N_γ = 2(N_q−1)·tanφ",
        standard="EN 1997-1", clause="7.2 / Annex F", title="地基极限承载力",
        inputs={"q_ult": "qult_kpa", "c": "cohesion_kpa", "N_c": "nc",
                "q′": "q_kpa", "N_q": "nq", "γ": "gamma_kn_m3", "B": "width_m",
                "N_γ": "ngamma"},
        output="q_ult", unit="kPa")),
    register(Formula(
        key="EN1997.eccentricity",
        expression="e = M_Ed / V_Ed ;  e > B/6 时 R/V = (B − 2e)/(3B) ，否则取 1",
        standard="EN 1997-1", clause="7.2.2", title="偏心受压的承载力折减",
        inputs={"e": "eccentricity_m", "B": "width_m", "V_Ed": "vertical_kN",
                "R/V": "reduction"},
        output="偏心折减", unit="—")),
    register(Formula(
        key="EN1997.settlement",
        expression="s = Σ (Δσ′/E_s)·H + s_c",
        standard="EN 1997-1", clause="Annex H.2", title="地基沉降",
        inputs={"s": "settlement_m", "Δσ′": "stress_increase_kpa",
                "E_s": "es_kpa", "H": "layer_thickness_m"},
        output="s", unit="m",
        note="按分层计算；固结沉降与次固结另计。")),
    register(Formula(
        key="EN1997.pile.group.settlement",
        expression="d_eq = 1,13·s ;  s_G = s_单桩(d_eq)",
        standard="EN 1997-1", clause="Annex H.4", title="群桩沉降（等效桩法）",
        inputs={"d_eq": "equivalent_diameter_m", "s": "spacing_m",
                "s_G": "group_settlement_m"},
        output="s_G", unit="m",
        note="等效桩法适用于打入式摩擦桩群；需有单桩沉降计算与土层参数。")),
]

# --- EN 1337 · Bridge bearings --------------------------------------------

EN1337 = [
    register(Formula(
        key="EN1337.horizontal",
        expression="K_h = G · A / t",
        standard="EN 1337-3", clause="5.2", title="弹性支座水平刚度",
        inputs={"K_h": "k_horizontal_kN_m", "G": "shear_modulus_kN_m2",
                "A": "area_m2", "t": "thickness_m"},
        output="K_h", unit="kN/m")),
    register(Formula(
        key="EN1337.vertical",
        expression="K_v = E_eff · A / t",
        standard="EN 1337-3", clause="5.2", title="弹性支座竖向刚度",
        inputs={"K_v": "k_vertical_kN_m", "E_eff": "compression_modulus_kN_m2",
                "A": "area_m2", "t": "thickness_m"},
        output="K_v", unit="kN/m")),
    register(Formula(
        key="EN1337.rotation",
        expression="θ = e / r ,  e = M_Ed / R_Ed",
        standard="EN 1337-4", clause="5.1", title="支座转动",
        inputs={"θ": "rotation_rad", "e": "eccentricity_m", "R_Ed": "vertical_kN",
                "M_Ed": "moment_kNm"},
        output="θ", unit="rad")),
    register(Formula(
        key="EN1337.shear.strain",
        expression="γ = τ / G = (H / A) / G ;  γ / γ_fail ≤ 0,7",
        standard="EN 1337-3", clause="5.3", title="支座剪切应变",
        inputs={"γ": "strain", "H": "horizontal_kN", "A": "area_m2",
                "G": "shear_modulus_kN_m2"},
        output="γ", unit="—")),
]

#: Grouped catalogue, used by the report and by the front end.
CATALOGUE = {
    "EN 1990": EN1990,
    "EN 1991": EN1991,
    "EN 1992": EN1992,
    "EN 1993": EN1993,
    "EN 1997": EN1997,
    "EN 1337": EN1337,
}
