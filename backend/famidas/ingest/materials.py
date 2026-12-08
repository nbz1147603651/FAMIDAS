"""Material grade to design strength.

The designer export names a material by its Chinese grade and leaves the
mechanical properties to the standard. The workbench has to resolve the
grade into the values the verification kernel needs, and it has to say which
standard it took them from, because the same grade means different numbers
under the Chinese and the European classification.

A Chinese concrete grade is a cube strength; the Eurocode classification uses
the cylinder strength, which is about 0,8 of the cube value. The mapping
below converts on that basis and records the conversion, so a calculation
book can show both numbers and the reason for the difference.
"""
from __future__ import annotations

import re


#: Chinese concrete grades: cube strength in MPa, with the Eurocode class
#: whose cylinder strength matches it and the modulus that goes with it.
CONCRETE = {
    "C25": {"cube": 25, "fck": 20, "en": "C20/25", "ecm": 30000},
    "C30": {"cube": 30, "fck": 25, "en": "C25/30", "ecm": 31000},
    "C35": {"cube": 35, "fck": 30, "en": "C30/37", "ecm": 33000},
    "C40": {"cube": 40, "fck": 32, "en": "C32/40", "ecm": 34000},
    "C45": {"cube": 45, "fck": 35, "en": "C35/45", "ecm": 34000},
    "C50": {"cube": 50, "fck": 40, "en": "C40/50", "ecm": 35000},
    "C55": {"cube": 55, "fck": 45, "en": "C45/55", "ecm": 36000},
    "C60": {"cube": 60, "fck": 50, "en": "C50/60", "ecm": 37000},
}

#: Reinforcing steel grades.
REBAR = {
    "HPB300": {"fyk": 300, "en": "B300"},
    "HRB400": {"fyk": 400, "en": "B400B"},
    "HRB500": {"fyk": 500, "en": "B500B"},
    "RRB400": {"fyk": 400, "en": "B400B"},
    "HRB400E": {"fyk": 400, "en": "B400C"},
    "HRB500E": {"fyk": 500, "en": "B500C"},
}

#: Prestressing steel: the grade string carries the strand diameter and the
#: tensile strength, for example D15.2-7(1860).
STRAND = {"1860": {"fpk": 1860, "area_mm2": 140.0},
          "1770": {"fpk": 1770, "area_mm2": 140.0},
          "1720": {"fpk": 1720, "area_mm2": 140.0}}


def resolve(material):
    """Return the mechanical properties of a material record.

    The record is returned unchanged when it already carries the values, so a
    project that supplied its own properties keeps them.
    """
    if not isinstance(material, dict):
        return material
    if all(key in material for key in ("fck_mpa", "e_kN_m2")):
        return material
    resolved = dict(material)
    grade = str(material.get("grade") or material.get("name") or "").strip()
    kind = str(material.get("type") or "").strip()
    concrete = CONCRETE.get(grade.upper())
    if concrete:
        resolved.update(fck_mpa=concrete["fck"], cube_mpa=concrete["cube"],
                        en_class=concrete["en"],
                        e_kN_m2=concrete["ecm"] * 1000.0,
                        weight_kN_m3=25.0, poisson=0.2, alpha_per_C=1.0e-5,
                        type="concrete", mapping="GB/T 50010 立方体强度 → EN 1992 圆柱体强度")
        return resolved
    rebar = REBAR.get(grade.upper())
    if rebar:
        resolved.update(fyk_mpa=rebar["fyk"], en_grade=rebar["en"],
                        e_kN_m2=200000.0 * 1000.0, weight_kN_m3=78.5,
                        poisson=0.3, alpha_per_C=1.2e-5, type="steel",
                        mapping="GB/T 1499 钢筋牌号 → EN 1992 钢筋等级")
        return resolved
    match = re.search(r"(\d{4})", grade)
    if match and (kind == "预应力" or grade.upper().startswith("D")):
        strand = STRAND.get(match.group(1))
        if strand:
            resolved.update(fpk_mpa=strand["fpk"], area_mm2=strand["area_mm2"],
                            e_kN_m2=195000.0 * 1000.0, weight_kN_m3=78.5,
                            poisson=0.3, alpha_per_C=1.2e-5, type="prestressing",
                            mapping="GB/T 5224 钢绞线 → EN 10138 预应力钢筋")
            return resolved
    return resolved


def resolve_all(materials):
    """Resolve every material record in a list."""
    return [resolve(material) for material in materials or []]
