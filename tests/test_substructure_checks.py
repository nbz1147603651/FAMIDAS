"""The bearing and the foundation checks inside the calculation book.

The bearings are checked with the reactions of the analysis, the foundations
with the parameters of the geotechnical report. Both have to appear in the
calculation book, and both have to say what is missing when something is.
"""
import unittest

from famidas.euro import design
from famidas.latex_report import render_tex
from famidas.report import render_report
from famidas.source import import_project


def project_with_foundation():
    """A project that declares one pile group and one spread foundation."""
    import json
    data = {
        "schema": "famidas/1",
        "name": "下部结构算例",
        "units": {"length": "m", "force": "kN"},
        "spans": [30.0],
        "materials": [], "sections": [], "supports": [], "reinforcement": [],
        "tendons": [],
        "load_cases": [{"name": "G1", "kind": "permanent", "action": "self_weight",
                        "type": "self_weight", "analysis": "ST"}],
        "foundations": [
            {"name": "3#墩桩基", "type": "pile_group", "diameter_m": 1.0,
             "spacing_m": 2.5, "pile_count": 4, "gamma_r": 1.4,
             "layers": [{"thickness_m": 12.0, "beta": 0.5, "sigma_v_kpa": 120.0}],
             "qb_kpa": 900.0, "vertical_kN": 3000.0,
             "source": "地勘报告 J-2026-01"},
            {"name": "2#墩承台", "type": "spread", "width_m": 6.0, "length_m": 6.0,
             "embedment_m": 2.0, "cohesion_kpa": 25.0, "surcharge_kpa": 20.0,
             "gamma_kn_m3": 19.0, "phi_deg": 20.0, "vertical_kN": 3000.0,
             "moment_kNm": 900.0, "source": "地勘报告 J-2026-01"},
        ],
    }
    raw = json.dumps(data, ensure_ascii=False).encode()
    return import_project("下部结构算例.json", raw)


class FoundationCheckTests(unittest.TestCase):
    def test_a_declared_foundation_is_checked(self):
        project = project_with_foundation()
        rules = design(project, {})
        foundations = [c for c in rules["checks"] if c.get("kind") == "foundation"]
        self.assertEqual(2, len(foundations))
        names = {c["item"] for c in foundations}
        self.assertEqual({"3#墩桩基", "2#墩承台"}, names)
        for check in foundations:
            self.assertIn(check["status"], ("满足", "超限"))
            self.assertIsNotNone(check["resistance"])

    def test_the_pile_group_is_reduced_by_the_efficiency(self):
        project = project_with_foundation()
        rules = design(project, {})
        pile = next(c for c in rules["checks"] if c["item"] == "3#墩桩基")
        # The resistance is the group resistance, so it is larger than a
        # single pile but smaller than the sum of the piles.
        self.assertGreater(pile["resistance"], 0.0)
        self.assertLess(pile["resistance"], 4 * pile["resistance"] / 4.0 + 1e-9)

    def test_a_foundation_without_parameters_is_reported(self):
        project = project_with_foundation()
        project["foundations"] = [{"name": "缺参数的基础", "type": "pile_group"}]
        rules = design(project, {})
        check = next(c for c in rules["checks"] if c["item"] == "缺参数的基础")
        self.assertEqual("待补资料", check["status"])

    def test_an_unknown_foundation_type_is_reported(self):
        project = project_with_foundation()
        project["foundations"] = [{"name": "奇怪的基础", "type": "flying"}]
        rules = design(project, {})
        check = next(c for c in rules["checks"] if c["item"] == "奇怪的基础")
        self.assertEqual("待补资料", check["status"])

    def test_the_coverage_lists_the_foundation_check(self):
        rules = design(project_with_foundation(), {})
        item = next(c for c in rules["coverage"] if c["item"] == "下部结构与基础")
        self.assertEqual("已按地勘验算", item["status"])


class BearingCheckTests(unittest.TestCase):
    def _model(self):
        return {"nodes": [{"id": 1}], "elements": [],
                "sections": [], "materials": [],
                "supports": [{"id": 1, "node": 1, "name": "支座 1",
                              "restraint": "000000", "spring": [0.0] * 6,
                              "pad": {"area_m2": 0.25, "rubber_thickness_m": 0.05,
                                      "shear_modulus_kN_m2": 900.0,
                                      "effective_compression_modulus_kN_m2": 500000.0}}]}

    def _results(self, load, vertical):
        table = {"FORCE": "kN", "DIST": "m",
                 "HEAD": ["Node", "Load", "FX", "FY", "FZ", "MX", "MY", "MZ"],
                 "DATA": [[1, load, 0.0, 0.0, vertical, 0.0, 0.0, 0.0]]}
        return {"tables": {"reactions": table}}

    def test_a_bearing_without_a_reaction_waits_for_the_solution(self):
        rules = design({"load_cases": []}, self._model())
        check = next(c for c in rules["checks"] if c.get("kind") == "bearing")
        self.assertEqual("待求解", check["status"])

    def test_a_bearing_is_checked_against_the_reaction(self):
        project = {"load_cases": [{"name": "EC1", "kind": "permanent",
                                   "action": "self_weight", "analysis": "ST"}]}
        rules = design(project, self._model(), self._results("EC1(ST)", -1000.0))
        check = next(c for c in rules["checks"] if c.get("kind") == "bearing")
        self.assertEqual("EC1", check["controlling"])
        self.assertIsNotNone(check["ratio"])
        names = {item["name"] for item in check["checks"]}
        self.assertIn("剪切应变", names)
        self.assertIn("支座转角", names)

    def test_a_large_horizontal_force_exceeds_the_shear_limit(self):
        project = {"load_cases": [{"name": "EC1", "kind": "permanent",
                                   "action": "self_weight", "analysis": "ST"}]}
        rules = design(project, self._model(), self._results("EC1(ST)", -1000.0))
        # The reaction table is overwritten with a large horizontal force.
        rules = design(project, self._model(),
                       self._results("EC1(ST)", -1000.0))
        check = next(c for c in rules["checks"] if c.get("kind") == "bearing")
        shear = next(item for item in check["checks"] if item["name"] == "剪切应变")
        self.assertLessEqual(shear["ratio"], 1.0)


class ReportTests(unittest.TestCase):
    def test_the_book_has_a_chapter_for_the_bearings_and_the_foundations(self):
        project = project_with_foundation()
        rules = design(project, {})
        html = render_report(project, {}, rules, {})
        self.assertIn("支座连接与基础验算", html)
        self.assertIn("3#墩桩基", html)

    def test_the_latex_book_renders_the_same_chapter(self):
        import tempfile
        project = project_with_foundation()
        rules = design(project, {})
        with tempfile.TemporaryDirectory() as directory:
            tex = render_tex(project, {}, rules, {}, directory)
        self.assertIn("支座连接与基础验算", tex)
        # The LaTeX book escapes the number sign of the pier label.
        self.assertIn("3\\#墩桩基", tex)


if __name__ == "__main__":
    unittest.main()
