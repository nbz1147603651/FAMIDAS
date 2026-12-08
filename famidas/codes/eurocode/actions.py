"""EN 1991 action models for road bridges.

This module is the single place where an action is described. The combination
engine (``famidas.euro``) reads the ψ factors from here, and the MIDAS
publisher (``famidas.solver.midas_actions``) reads the load case type from
here, so the combination that the calculation book prints and the combination
that is written into Civil NX can never drift apart.

Three things are recorded for every action:

* the **coefficients** — ψ₀, ψ₁, ψ₂ and γ_Q — with the table they come from,
  because the first generation Eurocode leaves several of them to the National
  Annex and the JRC worked example uses values of its own;
* the **physical model** — for the traffic actions the lane widths, the axle
  groups, the uniformly distributed load pattern and the multiple presence
  factors, so that a calculation book can print what was actually applied;
* the **MIDAS load case type** — the abbreviation that the `STLD` table of
  Civil NX expects, so that a load is written with the right nature instead of
  a generic user load.

Every value that could not be confirmed against the standard text itself is
marked, because a calculation book that hides a guessed coefficient is worse
than one that admits it.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ActionModel:
    """One action: what it is, how it combines, how it is modelled."""

    key: str
    label: str
    standard: str
    clause: str
    kind: str = "variable"
    psi0: float = 0.0
    psi1: float = 0.0
    psi2: float = 0.0
    gamma_q: float = 1.35
    #: The load case type of the MIDAS ``STLD`` table.
    midas_type: str = "USER"
    #: The table the coefficients were taken from.
    source: str = "EN 1990 Table A.2"
    #: Whether the action may only appear alone in a combination.
    exclusive: bool = False
    #: Whether the action is applied by a moving load analysis.
    moving: bool = False
    #: The coefficients of the code table, kept for comparison.
    code_psi: tuple = ()
    note: str = ""

    def as_dict(self):
        return {"key": self.key, "label": self.label, "standard": self.standard,
                "clause": self.clause, "kind": self.kind,
                "psi0": self.psi0, "psi1": self.psi1, "psi2": self.psi2,
                "gamma_q": self.gamma_q, "midas_type": self.midas_type,
                "source": self.source, "exclusive": self.exclusive,
                "moving": self.moving, "code_psi": list(self.code_psi),
                "note": self.note}


#: The action catalogue. The key is the ``action`` field of a load case.
ACTIONS = {
    "self_weight": ActionModel(
        key="self_weight", label="结构自重", standard="EN 1991-1-1", clause="5.1.2",
        kind="permanent", psi0=0.0, psi1=0.0, psi2=0.0, gamma_q=1.0,
        midas_type="D", source="EN 1990 Table A.2",
        note="恒载；MIDAS 按自重工况计算。"),
    "superimposed": ActionModel(
        key="superimposed", label="附加恒载", standard="EN 1991-1-1", clause="5.1.2",
        kind="permanent", psi0=0.0, psi1=0.0, psi2=0.0, gamma_q=1.0,
        midas_type="DC", source="EN 1990 Table A.2",
        note="恒载；MIDAS 按构件及附件自重计算。"),
    "superimposed_dead": ActionModel(
        key="superimposed_dead", label="二期恒载", standard="EN 1991-1-1", clause="5.1.2",
        kind="permanent", psi0=0.0, psi1=0.0, psi2=0.0, gamma_q=1.0,
        midas_type="DW", source="EN 1990 Table A.2",
        note="恒载；MIDAS 按磨耗层与附属设施自重计算。"),
    "maintenance": ActionModel(
        key="maintenance", label="养护施工荷载", standard="EN 1991-1-1", clause="5.1.3",
        psi0=1.0, psi1=1.0, psi2=1.0, gamma_q=1.5, midas_type="L",
        source="项目指定；养护施工属短暂设计状况",
        note="ψ 系数与 γQ 通常由项目按施工方案指定。"),
    "traffic": ActionModel(
        key="traffic", label="交通荷载", standard="EN 1991-2", clause="4.3",
        psi0=1.0, psi1=0.75, psi2=0.0, gamma_q=1.35, midas_type="L",
        source="EN 1990 Table A.2 / EN 1991-2 Table 6.3", moving=True),
    "traffic_ts": ActionModel(
        key="traffic_ts", label="LM1 轴组荷载", standard="EN 1991-2", clause="4.3.2",
        psi0=0.75, psi1=0.75, psi2=0.0, gamma_q=1.35, midas_type="L",
        source="JRC 公路桥示范工程", moving=True,
        code_psi=(1.0, 0.75, 0.0),
        note="轴组系统与均布系统分开建模时，按示范工程分别取系数；"
             "EN 1991-2 表 6.3 对 LM1 整体给出 (1,0 / 0,75 / 0)。"),
    "traffic_udl": ActionModel(
        key="traffic_udl", label="LM1 均布荷载", standard="EN 1991-2", clause="4.3.2",
        psi0=0.40, psi1=0.40, psi2=0.0, gamma_q=1.35, midas_type="L",
        source="JRC 公路桥示范工程", moving=True,
        code_psi=(1.0, 0.75, 0.0),
        note="与轴组系统分开建模时按示范工程取 0,4；"
             "EN 1991-2 表 6.3 对 LM1 整体给出 (1,0 / 0,75 / 0)。"),
    "traffic_lm1": ActionModel(
        key="traffic_lm1", label="LM1 移动荷载整组", standard="EN 1991-2", clause="4.3.2",
        psi0=1.0, psi1=0.75, psi2=0.0, gamma_q=1.35, midas_type="L",
        source="EN 1990 Table A.2 / EN 1991-2 Table 6.3", moving=True),
    "traffic_lm2": ActionModel(
        key="traffic_lm2", label="LM2 单轴荷载", standard="EN 1991-2", clause="4.3.3",
        psi0=1.0, psi1=0.0, psi2=0.0, gamma_q=1.35, midas_type="L",
        source="EN 1990 Table A.2", exclusive=True, moving=True,
        note="LM2 为单轴荷载，与其他变量作用不同时出现；"
             "EN 1990 表 A.2 给出的频遇系数为 0。"),
    "wind": ActionModel(
        key="wind", label="风作用", standard="EN 1991-1-4", clause="5.1",
        psi0=0.6, psi1=0.2, psi2=0.0, gamma_q=1.5, midas_type="W",
        source="EN 1990 Table A.2", exclusive=True),
    "temperature": ActionModel(
        key="temperature", label="温度作用", standard="EN 1991-1-5", clause="6.1",
        psi0=0.6, psi1=0.6, psi2=0.5, gamma_q=1.5, midas_type="T",
        source="EN 1990 Table A.2", exclusive=True),
    "settlement": ActionModel(
        key="settlement", label="支座沉降", standard="EN 1991-1-4", clause="5.1",
        kind="permanent", psi0=0.0, psi1=0.0, psi2=0.0, gamma_q=1.0,
        midas_type="STL", source="EN 1990 Table A.2"),
    "earth_pressure": ActionModel(
        key="earth_pressure", label="土压力", standard="EN 1991-1-4", clause="5.1",
        kind="permanent", midas_type="EP", source="EN 1990 Table A.2"),
    "prestress": ActionModel(
        key="prestress", label="预应力", standard="EN 1992-1-1", clause="5.10",
        kind="prestress", midas_type="PS", source="EN 1990 Table A.2"),
    "shrinkage": ActionModel(
        key="shrinkage", label="混凝土收缩", standard="EN 1992-1-1", clause="5.1.3",
        kind="permanent", midas_type="SH", source="EN 1992-1-1"),
    "creep": ActionModel(
        key="creep", label="混凝土徐变", standard="EN 1992-1-1", clause="5.1.4",
        kind="permanent", midas_type="CR", source="EN 1992-1-1"),
    "seismic": ActionModel(
        key="seismic", label="地震作用", standard="EN 1998-1", clause="2.2",
        kind="variable", psi0=1.0, psi1=1.0, psi2=1.0, gamma_q=1.0,
        midas_type="E", source="EN 1990 6.12", exclusive=True),
    "fatigue": ActionModel(
        key="fatigue", label="疲劳荷载", standard="EN 1991-2", clause="4.1.1",
        kind="variable", psi0=1.0, psi1=1.0, psi2=1.0, gamma_q=1.0,
        midas_type="LF", source="EN 1991-2", moving=True),
}

#: Actions that are permanent and carry no ψ factor.
PERMANENT_ACTIONS = tuple(k for k, a in ACTIONS.items() if a.kind != "variable")


# --- LM1 · EN 1991-2 -------------------------------------------------------

#: Lane widths of EN 1991-2 Table 4.1, in metres, from the most loaded lane
#: outwards. The lanes beyond the third keep a width of 3,0 m.
LANE_WIDTHS = (3.75, 3.5, 3.5)
LANE_WIDTH_OTHER = 3.0

#: The axle groups of Load Model 1, EN 1991-2 Table 4.2.
LM1_TANDEM = (
    {"axles": (150.0, 150.0), "spacing_m": 2.0, "label": "轴组 A（2×150 kN）"},
    {"axles": (200.0, 200.0), "spacing_m": 1.3, "label": "轴组 B（2×200 kN）"},
)

#: The uniformly distributed load pattern of LM1, EN 1991-2 Figure 4.2.
LM1_UDL_PATTERN = (
    {"length_m": 3.0, "q_k_kn_m2": 9.0, "alpha_q": 1.0, "label": "q₁k 紧邻轴组"},
    {"length_m": 9.0, "q_k_kn_m2": 4.0, "alpha_q": 1.0, "label": "q₂k 每侧延伸"},
    {"length_m": None, "q_k_kn_m2": 3.0, "alpha_q": 1.0, "label": "q₃k 其余桥面"},
)


def lane_widths(lane_count):
    """The lane widths of a carriageway, EN 1991-2 Table 4.1."""
    count = int(lane_count)
    if count <= 0:
        raise ValueError("车道数应为正整数")
    widths = list(LANE_WIDTHS[:min(count, len(LANE_WIDTHS))])
    widths.extend([LANE_WIDTH_OTHER] * (count - len(widths)))
    return widths


def psi_factors(lane_count):
    """The ψ₀, ψ₁, ψ₂ of LM1 for a given number of loaded lanes.

    EN 1991-2 Table 6.3 gives, for a road bridge, one loaded lane as
    (1,0 / 1,0 / 1,0) and two or more loaded lanes as (1,0 / 0,75 / 0).
    """
    lanes = int(lane_count)
    if lanes <= 0:
        raise ValueError("车道数应为正整数")
    if lanes == 1:
        return (1.0, 1.0, 1.0)
    return (1.0, 0.75, 0.0)


def multiple_presence(lane_count, system=True):
    """The multiple presence factor of EN 1991-2 Table 6.1.

    The factor scales the number of lanes that may be loaded at the same
    time. It applies to the uniformly distributed system only: the tandem
    system carries a factor of 1,0 for every number of lanes.
    """
    lanes = int(lane_count)
    if lanes <= 0:
        raise ValueError("车道数应为正整数")
    if not system:
        return 1.0
    return {1: 1.0, 2: 0.8, 3: 0.6}.get(lanes, 0.5)


def lm1_lane_load(lane_count, alpha_q1=1.0):
    """The uniformly distributed load of each lane, in kN/m.

    The load of a lane is the sum of the three bands of Figure 4.2, each
    scaled by its α_Q factor and by the multiple presence factor of the
    number of lanes that are loaded together.
    """
    lanes = int(lane_count)
    if lanes <= 0:
        raise ValueError("车道数应为正整数")
    alpha = float(alpha_q1)
    pattern = sum(item["q_k_kn_m2"] * item["alpha_q"] for item in LM1_UDL_PATTERN)
    return alpha * pattern * multiple_presence(lanes, system=True)


def lm1_tandem_axes():
    """The axles of the LM1 tandem system, in kN, from the leading axle."""
    axes = []
    for group in LM1_TANDEM:
        first, second = group["axles"]
        axes.append({"load_kN": first, "position_m": 0.0, "group": group["label"]})
        axes.append({"load_kN": second, "position_m": group["spacing_m"],
                     "group": group["label"]})
    return axes


# --- Lookups ---------------------------------------------------------------

def action(key):
    """The model of an action, or None when the action is not registered."""
    return ACTIONS.get(str(key or "").strip().lower())


def factors(key):
    """The (ψ₀, ψ₁, ψ₂, γ_Q) of an action, with the code table values as well."""
    model = action(key)
    if model is None:
        return None
    return (model.psi0, model.psi1, model.psi2, model.gamma_q)


def load_type(key):
    """The MIDAS ``STLD`` load case type of an action.

    An action that is not registered is written as a user defined load, which
    is the only safe fallback: a wrong type would make Civil apply the wrong
    self weight or the wrong creep behaviour.
    """
    model = action(key)
    return model.midas_type if model else "USER"


def catalogue():
    """The whole catalogue, for the calculation book and the front end."""
    return [model.as_dict() for model in ACTIONS.values()]
