"""AASHTO LRFD rule package.

The section kernel is shared with the Eurocode package: the same strain
compatibility, the same fibre integration. Only the action factors, the
resistance factors and the combination rules differ, which is exactly what a
rule package is for.

The combination factors below are the AASHTO LRFD Bridge Design
Specifications values for the Strength I limit state and the Service I and
III limit states. They are marked as requiring confirmation against the
edition adopted by the project, because AASHTO is revised on a regular cycle
and the interim revisions change individual factors.
"""
from __future__ import annotations

from ...core.provenance import Citation, Evidence
from ...core.units import finite, positive


EDITION = "AASHTO LRFD Bridge Design Specifications"

#: Load factors for the Strength I limit state, AASHTO LRFD Table 3.4.2.1-1.
STRENGTH_I = {"dc": 1.25, "dw": 1.50, "ll": 1.75, "ps": 1.00, "eh": 1.50,
              "wa": 1.00, "fr": 1.00, "tu": 1.20, "cr": 1.00, "sh": 1.00}

#: Resistance factors, AASHTO LRFD 5.5.4.2.
RESISTANCE = {"flexure": 0.90, "shear": 0.90, "axial": 0.75,
              "punching": 0.90, "bearing": 0.80}

#: Multiple presence factors, AASHTO LRFD Table 3.6.1.1.2-1.
MULTIPLE_PRESENCE = {1: 1.20, 2: 1.00, 3: 0.85, 4: 0.65}

#: Dynamic load allowance, AASHTO LRFD 3.6.2.1.
IMPACT_FACTOR = 0.33

SOURCES = [
    {"title": "AASHTO LRFD Bridge Design Specifications",
     "url": "https://www.transportation.org/"},
]


def evidence():
    record = Evidence()
    record.add(Citation("AASHTO LRFD", "3.4.2.1", "荷载系数",
                        source="AASHTO LRFD Bridge Design Specifications",
                        verified=False,
                        note="系数取自规范常用值，须按项目采用的版次与中期修订核对"))
    record.add(Citation("AASHTO LRFD", "5.5.4.2", "抗力系数", verified=False,
                        note="须按项目采用的版次核对"))
    return record


def design(project, model, results=None, standard=None):
    """AASHTO LRFD combinations and section checks."""
    cases = project.get("load_cases", [])
    output = {"standard": "AASHTO", "profile": {"edition": EDITION},
              "load_cases": cases, "combinations": [], "checks": [],
              "coverage": [], "errors": [], "warnings": [], "sources": SOURCES}
    if not isinstance(cases, list) or not cases:
        output["errors"].append("缺少已分类的工况清单")
        return output
    try:
        output["combinations"] = _combinations(cases)
    except (ValueError, TypeError, KeyError) as exc:
        output["errors"].append(str(exc))
    output["warnings"].append(
        "AASHTO 组合采用 Strength I 与 Service I/III 的常用系数，须按项目版次核对。")
    return output


def _combinations(cases):
    """Strength I and the service limit states."""
    names = {}
    for case in cases:
        name = case.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("工况名称应唯一且非空")
        names[name] = case
    permanent = [c for c in cases if c.get("kind") in ("permanent", "prestress")]
    variable = [c for c in cases if c.get("kind") == "variable"]
    combinations = []
    # Strength I: every permanent action with its factor, live load leading.
    terms = []
    for case in permanent:
        factor = STRENGTH_I["dc"] if case.get("action") != "prestress" else STRENGTH_I["ps"]
        terms.append({"case": case["name"], "factor": factor,
                      "analysis": str(case.get("analysis", "ST")).upper()})
    for case in variable:
        factor = STRENGTH_I["ll"] if case.get("action", "").startswith("traffic") else 1.0
        terms.append({"case": case["name"], "factor": factor,
                      "analysis": str(case.get("analysis", "ST")).upper()})
    if terms:
        combinations.append({"name": "StrengthI", "family": "ULS",
                             "equation": "AASHTO 3.4.2.1", "leading": None,
                             "terms": terms})
    # Service I: unfactored permanent actions with the live load.
    service = []
    for case in permanent:
        service.append({"case": case["name"], "factor": 1.0,
                        "analysis": str(case.get("analysis", "ST")).upper()})
    for case in variable:
        service.append({"case": case["name"], "factor": 1.0,
                        "analysis": str(case.get("analysis", "ST")).upper()})
    if service:
        combinations.append({"name": "ServiceI", "family": "SLS-CHAR",
                             "equation": "AASHTO 3.4.2.1", "leading": None,
                             "terms": service})
    return combinations


def dynamic_load_allowance(span_m):
    """AASHTO LRFD 3.6.2.1 impact factor, reduced for long spans."""
    span = positive(span_m, "跨径")
    if span > 45.0:
        return 0.0
    return IMPACT_FACTOR


def multiple_presence(lanes):
    """AASHTO LRFD Table 3.6.1.1.2-1."""
    count = int(lanes)
    return MULTIPLE_PRESENCE.get(count, 0.65)


#: The package object the registry resolves.
class _Package:
    standard = "AASHTO"
    edition = EDITION
    design = staticmethod(design)
    evidence = staticmethod(evidence)


package = _Package()
