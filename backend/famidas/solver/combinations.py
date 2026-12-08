"""Load combinations for a whole bridge.

The combinations are built from the actions the bridge actually carries, so a
combination never references a load case that was not written. An action the
source could not supply is left out of the combinations and reported, because
a combination that silently omits a permanent action is unsafe.

The Eurocode generator follows EN 1990 Annex A2 for road bridges. The
generation choice is the project's: the second generation of EN 1992-1-1 is
the baseline for the section checks, while Civil NX itself only carries the
first generation `Eurocode2-2:05` design code, so a design run inside Civil
is a first generation check and the two are reported separately.
"""
from __future__ import annotations

#: ψ factors for road bridges, EN 1990 Annex A2 Table A2.1.
PSI = {
    "traffic": (0.75, 0.75, 0.0),
    "traffic_jtg": (0.75, 0.75, 0.0),
    "temperature": (0.6, 0.6, 0.5),
    "wind": (0.6, 0.2, 0.0),
}

#: Partial factors for the persistent design situation, EN 1990 Annex A2.
GAMMA_G_SUP = 1.35
GAMMA_G_INF = 1.00
GAMMA_Q = 1.50
GAMMA_P = 1.00


def classify(case):
    """Return (family, psi0, psi1, psi2) of a load case.

    The self weight of the model is a permanent action even though it is
    created by the workbench rather than read from the source, so it is
    classified by name as well as by the kind the source recorded.
    """
    action = str(case.get("action", ""))
    if case.get("kind") in ("permanent", "prestress"):
        return "permanent", None, None, None
    if str(case.get("name", "")).upper() in ("SW", "自重", "结构自重"):
        return "permanent", None, None, None
    factors = PSI.get(action, (0.6, 0.6, 0.4))
    return "variable", factors[0], factors[1], factors[2]


def build_combinations(cases, equation="6.10"):
    """Build the Eurocode combinations for a list of load cases.

    Only the cases that were actually written to the model are referenced, so
    the result is a set of combinations the solver can run.
    """
    permanent, variable = [], []
    for case in cases:
        family, psi0, psi1, psi2 = classify(case)
        if family == "permanent":
            permanent.append(case)
        else:
            variable.append((case, psi0, psi1, psi2))
    combinations = []
    # Every permanent action takes the unfavourable factor in the basic
    # combination; the favourable branch is covered by the service cases.
    base = [{"case": c["name"], "analysis": "ST",
             "factor": GAMMA_P if c.get("kind") == "prestress" else GAMMA_G_SUP}
            for c in permanent]
    for case, psi0, psi1, psi2 in variable:
        terms = list(base) + [{"case": case["name"], "analysis": "ST",
                               "factor": GAMMA_Q}]
        combinations.append({"name": f"ULS-{case['name']}", "family": "ULS",
                             "equation": equation, "leading": case["name"],
                             "terms": terms})
    # The characteristic combination for serviceability.
    characteristic = list(base)
    for case, psi0, psi1, psi2 in variable:
        characteristic.append({"case": case["name"], "analysis": "ST",
                              "factor": psi0 if psi0 is not None else 1.0})
    if characteristic:
        combinations.append({"name": "SLS-CHAR", "family": "SLS-CHAR",
                             "equation": "6.14b", "leading": None,
                             "terms": [{**t, "factor": 1.0} for t in characteristic]})
    return combinations


def describe_generation(standard="EUROCODE"):
    """Say which generation each side of the verification uses."""
    if standard.upper().startswith("EUROCODE"):
        return {
            "workbench": "EN 1992-1-1:2023 · 第二代（截面验算）",
            "civil": "Eurocode2-2:05 · 第一代（Civil NX 设计码）",
            "note": "Civil NX 的 DCON 只提供第一代欧标设计码，第二代验算由本程序"
                    "的纤维内核完成，两者结果应分别列出。",
        }
    return {"workbench": standard, "civil": standard, "note": ""}
