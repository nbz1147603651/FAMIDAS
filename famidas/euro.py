"""First-generation Eurocode road-bridge action combinations, with explicit provenance."""
from __future__ import annotations

from itertools import combinations, product
from math import isfinite

from .codes.eurocode import actions as action_models
from .verification import check_model
from .project_codes import use_project_package


SOURCES = [
    {"title": "JRC EUR 25193 EN · Bridge Design to Eurocodes, §§3.9, 4, 5",
     "url": "https://publications.jrc.ec.europa.eu/repository/handle/JRC68415"},
    {"title": "JRC Handbook 4 · Design of bridges, Table 10",
     "url": "https://eurocodes.jrc.ec.europa.eu/publications/handbook-4-design-bridges"},
    {"title": "JRC · Nationally Determined Parameters",
     "url": "https://eurocodes.jrc.ec.europa.eu/en-eurocodes-implementation/nationally-determined-parameters"},
]

# First-generation EN 1990 A2, road bridges, persistent STR set B.
# National choices and project traffic conditions can change these values.
# Entries are ψ0, ψ1, ψ2 and γQ, in that order. The coefficients live in the
# action catalogue so that the combination engine and the MIDAS publisher
# read the same numbers; the table below is only a view of it.
ACTION_FACTORS = {key: (model.psi0, model.psi1, model.psi2, model.gamma_q)
                  for key, model in action_models.ACTIONS.items()}
TRAFFIC_LM1 = {"traffic_ts", "traffic_udl", "traffic_lm1"}
FAMILIES = {
    "ULS": "承载能力 · STR 持久/短暂",
    "SLS-CHAR": "正常使用 · 特征组合",
    "SLS-FREQ": "正常使用 · 频遇组合",
    "SLS-QP": "正常使用 · 准永久组合",
}
PROFILE = {
    "edition": "EN 1990:2002+A1:2005 附录 A2 · 公路桥",
    "national_annex": "",
    "equation": "6.10",
    "gamma_g_sup": 1.35, "gamma_g_inf": 1.0,
    "gamma_p": 1.0, "xi": 0.85,
}


def number(value):
    if isinstance(value, bool):
        raise ValueError("系数必须为有限数值")
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ValueError("系数必须为有限数值") from None
    if not isfinite(result) or result < 0:
        raise ValueError("系数必须是非负有限数值")
    return result


def _prepare(cases):
    groups, permanent, names = {}, [], set()
    for raw in cases:
        if not isinstance(raw, dict):
            raise ValueError("每个工况须为一个对象")
        case = raw.copy()
        name = case.get("name")
        if not isinstance(name, str) or not name.strip() or name != name.strip() or name.casefold() in names:
            raise ValueError("工况名称应唯一、非空，且首尾无空格")
        names.add(name.casefold())
        case["analysis"] = str(case.get("analysis", "ST")).upper()
        if case["analysis"] not in ("ST", "MV"):
            raise ValueError(f"{name} 的分析类别超出当前组合实现范围")
        kind = case.get("kind")
        if kind in ("permanent", "prestress"):
            permanent.append(case)
            continue
        if kind != "variable":
            raise ValueError(f"{name} 缺少明确的作用分类 kind")
        action = case.get("action", "")
        if action == "traffic_lm1":
            if case["analysis"] != "MV":
                raise ValueError(f"{name} 的整组 LM1 必须采用移动荷载分析")
            if any(key in case for key in ("psi0", "psi1", "psi2")):
                raise ValueError(f"{name} 的 TS 与 UDL 代表值应分别施加，整组标量 ψ 不适用")
            case["gamma_q"] = number(case.get("gamma_q", 1.35))
            if not case["gamma_q"]:
                raise ValueError(f"{name} 的不利分项系数须为正数")
            group = case.get("group", "gr1a")
            groups.setdefault(group, []).append(case)
            continue
        fallback = ACTION_FACTORS.get(action, (None,) * 4)
        if action == "traffic_jtg":
            # A Chinese highway traffic model cannot be combined as a
            # Eurocode load model: the axle groups, the lane widths and the
            # adjustment factors are all different. The case is carried
            # through as an unclassified variable action so the rest of the
            # project can still be verified, and the gap is reported.
            for key, value in zip(("psi0", "psi1", "psi2", "gamma_q"), (0.75, 0.75, 0.0, 1.35)):
                case[key] = number(case.get(key, value))
            case.setdefault("group", name)
            groups.setdefault(case["group"], []).append(case)
            continue
        for index, key in enumerate(("psi0", "psi1", "psi2", "gamma_q")):
            try:
                case[key] = number(case.get(key, fallback[index]))
            except ValueError as exc:
                raise ValueError(f"{name} 需要有效的 {key}") from exc
            if key.startswith("psi") and case[key] > 1:
                raise ValueError(f"{name} 的 {key} 须在 0 至 1 之间")
        if not case["gamma_q"]:
            raise ValueError(f"{name} 的不利分项系数须为正数")
        if not case["psi2"] <= case["psi1"] <= case["psi0"] and action != "traffic_lm2":
            # ψ1 may exceed ψ0 for certain explicitly specified traffic groups.
            if not case.get("factor_reference"):
                raise ValueError(f"{name} 的非典型 ψ 系数顺序需要 factor_reference")
        if action in ("wind", "temperature"):
            case.setdefault("exclusive_group", action)
        default_group = "gr1a" if action in ("traffic_udl", "traffic_ts") else name
        group = case.get("group", default_group)
        if not isinstance(group, str) or not group:
            raise ValueError(f"{name} 的作用组名称为空")
        groups.setdefault(group, []).append(case)
    traffic = [c for group in groups.values() for c in group if c.get("action") in TRAFFIC_LM1]
    if len(traffic) > 1 and any(c["analysis"] == "MV" for c in traffic):
        raise ValueError("整组 LM1 移动车应保持 TS / UDL 同位，不能组合独立车辆包络")
    return permanent, groups

def _permanent_source(case):
    """The physical source a permanent action belongs to.

    Cases that share a source must take the same partial factor, otherwise
    the combination count grows with permutations that cannot occur.
    """
    return case.get("permanent_source") or case.get("action") or case["name"]


def _permanent_sets(cases, profile, equation):
    # One γ choice per independent permanent source, shared across its load cases.
    permanent_sources = {}
    for case in cases:
        if case["kind"] == "permanent":
            permanent_sources.setdefault(_permanent_source(case), []).append(case)
    if len(permanent_sources) > 12:
        raise ValueError("永久作用来源过多，请核对同源作用分组")
    inf = profile["gamma_g_inf"]
    sup = profile["gamma_g_sup"] * (profile["xi"] if equation == "6.10b" else 1.0)
    factors = list(dict.fromkeys((inf, sup))) if equation else [1.0]
    for choices in product(factors, repeat=len(permanent_sources)):
        by_source = dict(zip(permanent_sources, choices))
        terms = []
        for case in cases:
            if case["kind"] == "prestress":
                factor = profile["gamma_p"] if equation else 1.0
            else:
                factor = by_source[_permanent_source(case)]
            if factor:
                terms.append(_term(case, factor))
        yield terms


def _term(case, factor):
    return {"case": case["name"], "factor": round(factor, 9), "analysis": case["analysis"]}


def _compatible(active, groups, leading):
    actions = {case.get("action") for g in active for case in groups[g]}
    if "wind" in actions and "temperature" in actions:
        return False
    lm1 = bool(actions & TRAFFIC_LM1)
    if "traffic_lm2" in actions and len(active) > 1:
        return False
    if lm1 and "wind" in actions:
        # JRC §3.9.3: wind alone when leading; accompanying wind has a cap F*w.
        if not leading or any(c.get("action") == "wind" for c in groups[leading]):
            return False
    exclusive = {}
    for group in active:
        for case in groups[group]:
            key = case.get("exclusive_group")
            if key and exclusive.setdefault(key, group) != group:
                return False
    return True


def _variable_terms(groups, active, leading, family, equation):
    terms = []
    has_traffic = any(c.get("action") in TRAFFIC_LM1
                      for g in active for c in groups[g])
    for group in active:
        for case in groups[group]:
            lead = group == leading
            if case.get("action") == "traffic_lm1":
                if family == "SLS-QP" or (family == "SLS-FREQ" and not lead):
                    continue
                if family == "SLS-FREQ":
                    representation = "frequent"
                else:
                    representation = "characteristic" if lead and equation != "6.10a" else "accompanying"
                term = _term(case, case["gamma_q"] if family == "ULS" else 1.0)
                terms.append(dict(term, representation=representation))
                continue
            if family == "SLS-QP":
                factor = case["psi2"]
            elif family == "SLS-FREQ":
                factor = case["psi1" if lead else "psi2"]
            else:
                factor = 1.0 if lead and equation != "6.10a" else case["psi0"]
            if case.get("action") == "wind" and has_traffic and not lead and factor:
                factor = min(factor, number(case["traffic_wind_cap_ratio"]))
            if family == "ULS":
                factor *= case["gamma_q"]
            if factor:
                terms.append(_term(case, factor))
    return terms


def build_combinations(cases, profile):
    permanent, groups = _prepare(cases)
    all_actions = {c.get("action") for group in groups.values() for c in group}
    if "wind" in all_actions and all_actions & TRAFFIC_LM1:
        for group in groups.values():
            for case in group:
                if case.get("action") == "wind":
                    if "traffic_wind_cap_ratio" not in case:
                        raise ValueError("风与 gr1a 共存时须提供通车风力上限与特征风力之比 traffic_wind_cap_ratio")
                    number(case["traffic_wind_cap_ratio"])
    if len(groups) > 10:
        raise ValueError("变量作用组超过 10 组，请按物理同时性整理工况或分设计状况运行")
    out, seen = [], set()
    for family in FAMILIES:
        equations = (["6.10"] if profile["equation"] == "6.10" else ["6.10a", "6.10b"]) if family == "ULS" else [""]
        for equation in equations:
            for fixed in _permanent_sets(permanent, profile, equation):
                for size in range(len(groups) + 1):
                    for active in combinations(groups, size):
                        leaders = active if active and family != "SLS-QP" else (None,)
                        for leading in leaders:
                            if not _compatible(active, groups, leading):
                                continue
                            terms = fixed + _variable_terms(groups, active, leading, family, equation)
                            identity = (family, tuple(sorted((t["case"], t["factor"], t.get("representation", "")) for t in terms)))
                            if not terms or identity in seen:
                                continue
                            seen.add(identity)
                            if len(out) >= 4096:
                                raise ValueError("组合数超过 4096，需拆分计算工况或归并同源作用")
                            out.append({"name": f"EC{len(out)+1:04d}", "family": family,
                                        "equation": equation or {"SLS-CHAR": "6.14b", "SLS-FREQ": "6.15b", "SLS-QP": "6.16b"}[family],
                                        "leading": leading, "terms": terms})
    return out


def _describe_case(case):
    """A load case with the coefficients of its action attached.

    The engineer has to see, next to the name of the case, which Eurocode
    action it stands for, which ψ factors and which partial factor were
    used, and how the case will be written into Civil NX.
    """
    if not isinstance(case, dict):
        return case
    described = dict(case)
    model = action_models.action(case.get("action"))
    if model is not None:
        described["action_label"] = model.label
        described["standard"] = model.standard
        described["clause"] = model.clause
        described["psi0"] = case.get("psi0", model.psi0)
        described["psi1"] = case.get("psi1", model.psi1)
        described["psi2"] = case.get("psi2", model.psi2)
        described["gamma_q"] = case.get("gamma_q", model.gamma_q)
        described["factor_source"] = model.source
        described["midas_type"] = model.midas_type
        described["moving"] = model.moving
    return described


def design(project, model, results=None, standard=None):
    """Return JSON-serializable input, rules, evidence and missing verifications."""
    selected = str(standard or project.get("standard") or "EUROCODE").upper()
    if selected == "ASSHTO":
        selected = "AASHTO"
    available = selected in ("EC", "EN", "EUROCODE", "EUROCODES")
    profile = dict(PROFILE)
    cases = project.get("load_cases", [])
    # The second generation is the project baseline; the first generation
    # stays selectable because it is what the existing calculation books use.
    edition = str(project.get("eurocode_edition") or "G2").strip().upper()
    if edition in ("EN1992-2004", "EN1992-2023"):
        edition = "G1" if edition == "EN1992-2004" else "G2"
    if edition not in ("G1", "G2"):
        edition = "G2"
    output = {"standard": "EUROCODE" if available else selected, "profile": profile,
              "edition": edition if available else None,
              "load_cases": cases, "combinations": [], "checks": [], "coverage": [],
              "errors": [], "warnings": [], "sources": SOURCES if available else []}
    if available:
        output["load_cases"] = [_describe_case(case) for case in cases]
        output["action_catalogue"] = action_models.catalogue()
    if not available:
        output["profile"] = {}
        if selected in ("AASHTO", "CHINA"):
            # A schedule supplied by the project takes precedence over the
            # built-in factors, because it names the edition and the table
            # the project actually adopted.
            if isinstance(project.get("code_packages"), dict) and \
                    isinstance(project["code_packages"].get(selected), dict):
                return use_project_package(project, output)
            from .codes import aashto, china
            package = aashto if selected == "AASHTO" else china
            result = package.design(project, model, results, standard)
            result["coverage"] = list(result.get("coverage", [])) + [{
                "item": f"{selected} 构件验算", "status": "待实现",
                "detail": "组合已按规则包生成；截面验算仍由欧标纤维内核提供，"
                          "抗力系数与限值须按所选规范另行标定。"}]
            return result
        output["errors"].append(f"{selected} 未注册规范规则包")
        return output
    try:
        overrides = project.get("design_profile", {})
        unknown = set(overrides) - set(PROFILE)
        if unknown or ("edition" in overrides and overrides["edition"] != PROFILE["edition"]):
            raise ValueError("规范版次或参数超出当前欧标规则包")
        profile.update(overrides)
        for key in ("gamma_g_inf", "gamma_g_sup", "gamma_p", "xi"):
            profile[key] = number(profile[key])
        if (profile["gamma_g_inf"] > profile["gamma_g_sup"] or profile["gamma_g_sup"] == 0 or
                profile["gamma_p"] == 0 or not 0 < profile["xi"] <= 1):
            raise ValueError("永久作用分项系数上下限或折减系数无效")
        if profile["equation"] not in ("6.10", "6.10a/b"):
            raise ValueError("当前规则包支持 6.10 或 6.10a/b")
        if not isinstance(cases, list) or not cases:
            raise ValueError("缺少已分类的工况清单")
        output["combinations"] = build_combinations(cases, profile)
    except (ValueError, TypeError, KeyError) as exc:
        output["errors"].append(str(exc))
    if not profile["national_annex"]:
        output["warnings"].append("当前使用第一代欧标公路桥示范参数。项目所在地、国家附录及参数差异待核定。")
    if any(str(c.get("action")) in ("traffic_jtg", "traffic") for c in cases if isinstance(c, dict)):
        output["warnings"].append(
            "源模型的公路-I 级车辆荷载尚未转换为欧标 LM1。当前组合仅按一般变量作用处理，"
            "车道划分、轴组与均布荷载须按 EN 1991-2 重新定义后方可用于正式验算。")
    if not isinstance(cases,list) or not any(str(c.get("analysis", "")).upper() == "MV" for c in cases if isinstance(c, dict)):
        output["warnings"].append("缺少移动荷载工况。车道布置、车辆位置、横向分配及最不利包络待完成。")
    output["checks"], output["coverage"] = check_model(project, model, output["combinations"], results)
    return output
