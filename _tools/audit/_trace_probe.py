import sys

sys.path.insert(0, r'D:\VScode_mac\FAMIDAS')

from famidas.core.formula import Trace
from famidas.section_checks import section_from_project, shear_check

section = {"id": 1, "name": "墩身", "type": "rectangle", "width_m": 0.8, "height_m": 1.2}
material = {"id": 1, "name": "C40/50", "fck_mpa": 38.0, "e_kN_m2": 34000.0,
            "weight_kN_m3": 25.0, "fyk_mpa": 500.0}
reinforcement = [
    {"section_id": 1, "face": "bottom", "count": 4, "diameter_mm": 20, "z_m": 0.1},
    {"section_id": 1, "face": "top", "count": 4, "diameter_mm": 20, "z_m": 1.1},
]

fibre_section = section_from_project(section, material, reinforcement, None)

for edition in ("G2", "G1"):
    trace = Trace(title=f"shear {edition}")
    point = shear_check(fibre_section,
                        {"v": 900.0, "combination": "ULS1", "part": "Part I"},
                        "支点", 1, 0.5, code=edition, trace=trace)
    print(f"--- {edition} ---")
    print("  status:", point.get("status"), "ratio:", point.get("ratio"))
    print("  steps:", len(trace))
    for step in trace.steps:
        print("   ", step.formula.key, "->", step.substituted()[:150])
        print("    result:", step.result, "inputs:", step.inputs)
