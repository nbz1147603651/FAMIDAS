"""Tests for the designer import, the rule packages and the fibre checks."""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from famidas.core import section_fibre as sf
from famidas.codes import describe, resolve
from famidas.euro import design
from famidas.ingest.materials import resolve as resolve_material
from famidas.model import build_model
from famidas.section_checks import axial_bending_check, section_from_project, shear_check
from famidas.source import import_project

EXAMPLES = Path("D:/Program Files/Tonghao/方案设计师V2026企业版/Example")
BOX = next(EXAMPLES.glob("**/小箱梁1-静力计算模型(单梁法).json"), None)


def box_project():
    if BOX is None:
        raise unittest.SkipTest("方案设计师安装示例不可用")
    project = import_project(BOX.name, BOX.read_bytes())
    return project, build_model(project)


class MaterialTests(unittest.TestCase):
    def test_concrete_grade_maps_to_cylinder_strength(self):
        # C50 is a 50 MPa cube; the Eurocode class is C40/50.
        resolved = resolve_material({"name": "C50", "grade": "C50", "type": "混凝土"})
        self.assertEqual(40, resolved["fck_mpa"])
        self.assertEqual(50, resolved["cube_mpa"])
        self.assertEqual("C40/50", resolved["en_class"])
        self.assertEqual(35000 * 1000, resolved["e_kN_m2"])

    def test_rebar_and_strand(self):
        self.assertEqual(400, resolve_material({"grade": "HRB400", "type": "钢筋"})["fyk_mpa"])
        strand = resolve_material({"grade": "D15.2-7（1860）", "type": "预应力"})
        self.assertEqual(1860, strand["fpk_mpa"])
        self.assertEqual(140.0, strand["area_mm2"])

    def test_supplied_properties_are_kept(self):
        original = {"name": "自定", "fck_mpa": 33.0, "e_kN_m2": 3.2e7}
        self.assertIs(original, resolve_material(original))


class RulePackageTests(unittest.TestCase):
    def test_registry_resolves_every_standard(self):
        self.assertIsNotNone(resolve("EUROCODE"))
        self.assertIsNotNone(resolve("AASHTO"))
        self.assertIsNotNone(resolve("CHINA"))
        self.assertIn("2023", describe("EUROCODE"))
        self.assertIn("2004", describe("EUROCODE", "G1"))

    def test_china_builds_jtg_combinations(self):
        cases = [{"name": "G1", "kind": "permanent"},
                 {"name": "Q1", "kind": "variable", "action": "traffic"}]
        result = design({"load_cases": cases}, {}, standard="CHINA")
        self.assertEqual([], result["errors"])
        self.assertEqual("CHINA", result["standard"])
        self.assertGreater(len(result["combinations"]), 0)

    def test_aashto_builds_strength_and_service(self):
        cases = [{"name": "DC", "kind": "permanent"},
                 {"name": "LL", "kind": "variable", "action": "traffic"}]
        result = design({"load_cases": cases}, {}, standard="AASHTO")
        self.assertEqual([], result["errors"])
        families = {c["family"] for c in result["combinations"]}
        self.assertIn("ULS", families)
        self.assertIn("SLS-CHAR", families)


class DesignerImportTests(unittest.TestCase):
    def test_operation_actions_are_read(self):
        project, _ = box_project()
        self.assertGreater(len(project["load_cases"]), 0)
        # Every action records the standard it came from.
        self.assertTrue(all(c["source_standard"] == "JTG 2018"
                            for c in project["load_cases"]))
        kinds = {c["kind"] for c in project["load_cases"]}
        self.assertIn("permanent", kinds)
        self.assertIn("variable", kinds)

    def test_names_are_unique(self):
        project, _ = box_project()
        names = [c["name"] for c in project["load_cases"]]
        self.assertEqual(len(names), len(set(names)))

    def test_jtg_traffic_is_not_labelled_as_lm1(self):
        project, _ = box_project()
        for case in project["load_cases"]:
            if case["action"].startswith("traffic"):
                self.assertNotEqual("traffic_lm1", case["action"])

    def test_eurocode_reports_the_unconverted_traffic(self):
        project, model = box_project()
        result = design(project, model, standard="EUROCODE")
        self.assertEqual([], result["errors"])
        self.assertGreater(len(result["combinations"]), 0)
        self.assertTrue(any("尚未转换为欧标 LM1" in w for w in result["warnings"]))


class FibreCheckTests(unittest.TestCase):
    def test_box_girder_uses_the_fibre_kernel(self):
        project, _ = box_project()
        from famidas import verification as V
        section = project["sections"][0]
        self.assertTrue(V._needs_fibre(section, project))

    def test_box_section_area_matches_the_documented_value(self):
        project, _ = box_project()
        section = project["sections"][0]
        fibre_section = section_from_project(section, project["materials"][0],
                                             project["reinforcement"], 10.0)
        # The designer's own figure for the side girder at mid span.
        self.assertAlmostEqual(1.38526, fibre_section.area_m2(), places=4)

    def test_width_profile_follows_the_outline(self):
        project, _ = box_project()
        fibre_section = section_from_project(project["sections"][0],
                                             project["materials"][0],
                                             project["reinforcement"], 10.0)
        _, _, z_min, z_max = fibre_section.bounds()
        widths = [sf._width_at(fibre_section, z_min + (z_max - z_min) * i / 20.0)
                  for i in range(1, 20)]
        self.assertTrue(all(w >= 0 for w in widths))
        self.assertGreater(max(widths), min(widths))

    def test_axial_bending_reports_a_ratio(self):
        project, _ = box_project()
        fibre_section = section_from_project(project["sections"][0],
                                             project["materials"][0],
                                             project["reinforcement"], 10.0)
        samples = [{"n": -800.0, "my": 1500.0, "combination": "EC0001", "part": "Part 1/2"}]
        result = axial_bending_check(fibre_section, samples, "跨中", 1, 10.0)
        self.assertIn(result["status"], ("满足", "超限"))
        self.assertGreater(result["ratio"], 0.0)
        self.assertGreater(len(result["envelope"]), 20)

    def test_shear_check_reports_a_resistance(self):
        project, _ = box_project()
        fibre_section = section_from_project(project["sections"][0],
                                             project["materials"][0],
                                             project["reinforcement"], 10.0)
        result = shear_check(fibre_section,
                             {"v": 900.0, "combination": "EC0001", "part": "Part I"},
                             "支点", 1, 0.5)
        self.assertIn(result["status"], ("满足", "超限"))
        self.assertGreater(result["resistance"], 100.0)


if __name__ == "__main__":
    unittest.main()
