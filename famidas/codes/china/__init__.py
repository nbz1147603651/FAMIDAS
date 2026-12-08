"""Chinese highway bridge rule package.

The section kernel is shared with the Eurocode package. The action factors,
the combination rules and the material partial factors follow the Chinese
highway bridge standards, which use a different format from the Eurocodes:
the design value of an action is obtained by multiplying the characteristic
value by a partial factor and by the structural importance coefficient.

The values below are the ones in JTG 3362-2018 for the persistent design
situation. They are marked as requiring confirmation against the edition
adopted by the project.
"""
from __future__ import annotations

from ...core.provenance import Citation, Evidence
from ...core.units import finite, positive


EDITION = "JTG 3362-2018"

#: Structural importance coefficient, JTG 3362-2018 4.1.5.
GAMMA_0 = {"1": 1.1, "2": 1.0, "3": 0.9}

#: Partial factors for the persistent design situation, JTG 3362-2018 4.1.6.
FACTORS = {"permanent_unfavourable": 1.2, "permanent_favourable": 1.0,
           "prestress": 1.0, "variable": 1.4, "settlement": 1.0,
           "wind": 1.1, "temperature": 1.1}

#: Combination factors for variable actions, JTG 3362-2018 4.1.6.
PSI = {"traffic": 0.7, "wind": 0.75, "temperature": 0.8, "settlement": 1.0}

#: Material partial factors, JTG 3362-2018 4.2.
GAMMA_C = 1.45
GAMMA_S = 1.25

SOURCES = [
    {"title": "JTG 3362-2018 公路钢筋混凝土及预应力混凝土桥涵设计规范",
     "url": "https://www.mot.gov.cn/"},
]


def evidence():
    record = Evidence()
    record.add(Citation("JTG 3362-2018", "4.1.6", "作用分项系数",
                        source="公路钢筋混凝土及预应力混凝土桥涵设计规范",
                        verified=False,
                        note="系数取自规范常用值，须按项目采用的版次核对"))
    record.add(Citation("JTG 3362-2018", "4.2", "材料分项系数", verified=False,
                        note="须按项目采用的版次核对"))
    return record


def design(project, model, results=None, standard=None):
    """JTG 3362-2018 combinations."""
    cases = project.get("load_cases", [])
    output = {"standard": "CHINA", "profile": {"edition": EDITION},
              "load_cases": cases, "combinations": [], "checks": [],
              "coverage": [], "errors": [], "warnings": [], "sources": SOURCES}
    if not isinstance(cases, list) or not cases:
        output["errors"].append("缺少已分类的工况清单")
        return output
    try:
        output["combinations"] = _combinations(cases)
    except (ValueError, TypeError, KeyError) as exc:
        output["errors"].append(str(exc))
    output["warnings"].append("中国规范组合采用 JTG 3362-2018 常用系数，须按项目版次核对。")
    return output


def _combinations(cases):
    names = set()
    for case in cases:
        name = case.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("工况名称应唯一且非空")
        names.add(name)
    permanent = [c for c in cases if c.get("kind") in ("permanent", "prestress")]
    variable = [c for c in cases if c.get("kind") == "variable"]
    combinations = []
    gamma_0 = GAMMA_0["1"]
    # Basic combination: the permanent actions with their factor, the leading
    # variable action with its factor, the others with the combination factor.
    for leading in variable or [None]:
        terms = []
        for case in permanent:
            factor = (FACTORS["prestress"] if case.get("kind") == "prestress"
                      else FACTORS["permanent_unfavourable"])
            terms.append({"case": case["name"], "factor": gamma_0 * factor,
                          "analysis": str(case.get("analysis", "ST")).upper()})
        for case in variable:
            action = case.get("action", "")
            base = FACTORS["variable"]
            if leading is not None and case is leading:
                factor = base
            else:
                factor = base * PSI.get(action, 0.7)
            terms.append({"case": case["name"], "factor": gamma_0 * factor,
                          "analysis": str(case.get("analysis", "ST")).upper()})
        if terms:
            label = leading["name"] if leading else "永久"
            combinations.append({
                "name": f"基本组合-{label}", "family": "ULS",
                "equation": "JTG 3362-2018 4.1.6",
                "leading": leading["name"] if leading else None, "terms": terms})
    # Characteristic serviceability combination.
    service = []
    for case in permanent:
        service.append({"case": case["name"], "factor": 1.0,
                        "analysis": str(case.get("analysis", "ST")).upper()})
    for case in variable:
        service.append({"case": case["name"], "factor": 1.0,
                        "analysis": str(case.get("analysis", "ST")).upper()})
    if service:
        combinations.append({"name": "标准组合", "family": "SLS-CHAR",
                             "equation": "JTG 3362-2018 4.1.7", "leading": None,
                             "terms": service})
    return combinations


def design_compressive_strength(fck_mpa, gamma_c=GAMMA_C):
    """fcd = fck / gamma_c."""
    return positive(fck_mpa, "fck") / positive(gamma_c, "gamma_c")


def design_yield_strength(fyk_mpa, gamma_s=GAMMA_S):
    """fyd = fyk / gamma_s."""
    return positive(fyk_mpa, "fyk") / positive(gamma_s, "gamma_s")


class _Package:
    standard = "CHINA"
    edition = EDITION
    design = staticmethod(design)
    evidence = staticmethod(evidence)


package = _Package()
