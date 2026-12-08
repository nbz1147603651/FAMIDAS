"""The formula trace: a calculation book has to show its working.

The trace records which expression produced a result and with which numbers.
It was written but never exercised, so three defects in it stayed hidden:
the value lookup used the wrong key, the shear path of the first Eurocode
generation never recorded its formula, and the result was never carried to
the caller. These tests pin the behaviour down.
"""
import unittest

from famidas.core.formula import Trace, get
from famidas.section_checks import axial_bending_check, section_from_project, shear_check


def pier():
    """A rectangular pier section with reinforcement at both faces."""
    section = {"id": 1, "name": "墩身", "type": "rectangle",
               "width_m": 0.8, "height_m": 1.2}
    material = {"id": 1, "name": "C40/50", "fck_mpa": 38.0, "e_kN_m2": 34000.0,
                "weight_kN_m3": 25.0, "fyk_mpa": 500.0}
    reinforcement = [
        {"section_id": 1, "face": "bottom", "count": 4, "diameter_mm": 20, "z_m": 0.1},
        {"section_id": 1, "face": "top", "count": 4, "diameter_mm": 20, "z_m": 1.1},
    ]
    return section_from_project(section, material, reinforcement, None)


class FormulaEvaluationTests(unittest.TestCase):
    """`inputs` maps the symbol in the expression to the caller's key."""

    def test_the_values_are_looked_up_by_the_parameter_key(self):
        formula = get("EN1992.vrd.c.g2")
        step = formula.evaluate({"c_rd_c": 0.12, "rho_l": 0.01, "fck_mpa": 30.0,
                                  "v_min_mpa": 0.06, "k1": 0.1, "sigma_cp_mpa": 0.0})
        self.assertEqual(0.12, step.inputs["C_Rd,c"])
        self.assertEqual(30.0, step.inputs["f_ck"])

    def test_a_missing_input_is_reported_by_its_key(self):
        formula = get("EN1992.vrd.c.g2")
        with self.assertRaises(KeyError) as caught:
            formula.evaluate({"c_rd_c": 0.12})
        self.assertIn("rho_l", str(caught.exception))

    def test_the_expression_is_rendered_with_the_numbers(self):
        formula = get("EN1992.vrd.c.g2")
        step = formula.evaluate({"c_rd_c": 0.12, "rho_l": 0.01, "fck_mpa": 30.0,
                                  "v_min_mpa": 0.06, "k1": 0.1, "sigma_cp_mpa": 0.0})
        rendered = step.substituted()
        self.assertNotIn("C_Rd,c", rendered)
        self.assertIn("0.12", rendered)
        self.assertIn("30", rendered)

    def test_the_citation_names_the_standard_and_the_clause(self):
        formula = get("EN1992.vrd.c.g2")
        self.assertEqual("EN 1992-1-1:2023", formula.standard)
        self.assertIn("8.2.2", formula.clause)


class TraceTests(unittest.TestCase):
    def test_a_trace_records_the_steps_in_order(self):
        trace = Trace(title="t")
        trace.add(get("EN1992.vrd.c.g2"),
                  {"c_rd_c": 0.12, "rho_l": 0.01, "fck_mpa": 30.0,
                   "v_min_mpa": 0.06, "k1": 0.1, "sigma_cp_mpa": 0.0},
                  result=0.4)
        self.assertEqual(1, len(trace))
        self.assertEqual(0.4, trace.steps[0].result)

    def test_a_trace_serialises_for_the_report(self):
        trace = Trace(title="t")
        trace.add(get("EN1992.vrd.c.g2"),
                  {"c_rd_c": 0.12, "rho_l": 0.01, "fck_mpa": 30.0,
                   "v_min_mpa": 0.06, "k1": 0.1, "sigma_cp_mpa": 0.0},
                  result=0.4)
        payload = trace.as_dict()
        self.assertEqual("t", payload["title"])
        step = payload["steps"][0]
        for key in ("citation", "substituted", "output", "unit", "result", "remark"):
            self.assertIn(key, step)
        self.assertIn("EN 1992-1-1", step["citation"])


class CheckTraceTests(unittest.TestCase):
    """Every check that can be traced must carry its derivation."""

    def test_the_bending_check_records_its_formula(self):
        trace = Trace()
        point = axial_bending_check(pier(), [{"n": 0.0, "my": -500.0,
                                               "combination": "ULS1", "part": "Part I"}],
                                     "墩底", 7, 0.0, trace=trace)
        self.assertEqual(1, len(trace))
        self.assertIn("EN 1992-1-1", trace.steps[0].citation)

    def test_the_shear_check_records_its_formula_in_both_editions(self):
        for edition in ("G2", "G1"):
            with self.subTest(edition=edition):
                trace = Trace()
                point = shear_check(pier(), {"v": 900.0, "combination": "ULS1",
                                             "part": "Part I"},
                                    "支点", 1, 0.5, code=edition, trace=trace)
                self.assertEqual(1, len(trace), f"{edition} 未记录公式")
                self.assertIn("EN 1992-1-1", trace.steps[0].citation)

    def test_the_second_edition_records_the_aggregate_dependent_form(self):
        trace = Trace()
        shear_check(pier(), {"v": 900.0, "combination": "ULS1", "part": "Part I"},
                    "支点", 1, 0.5, code="G2", trace=trace)
        self.assertEqual("EN1992.vrd.c.g2", trace.steps[0].formula.key)


if __name__ == "__main__":
    unittest.main()
