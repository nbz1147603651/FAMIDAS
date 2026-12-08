import os
from pathlib import Path
import unittest

from backend.famidas.euro_convert import (CONCRETE_MAP, REBAR_MAP, PRESTRESS_MAP, convert)
from backend.famidas.euro import design
from backend.famidas.midas import build_plan
from backend.famidas.model import build_model
from backend.famidas.source import import_project


class MaterialMappingTests(unittest.TestCase):
    def test_strength_equivalent_concrete(self):
        # Chinese C50 is cube 50 MPa; EN equivalent is C40/50 (cylinder fck = 40).
        self.assertEqual("C40/50", CONCRETE_MAP["C50"]["en"])
        self.assertEqual(40, CONCRETE_MAP["C50"]["fck"])
        self.assertEqual(35000, CONCRETE_MAP["C50"]["Ecm"])
        self.assertEqual("C25/30", CONCRETE_MAP["C30"]["en"])
        self.assertEqual(25, CONCRETE_MAP["C30"]["fck"])

    def test_rebar_and_prestress(self):
        self.assertEqual(("B400B", 400), (REBAR_MAP["HRB400"]["en"], REBAR_MAP["HRB400"]["fyk"]))
        self.assertEqual(("B500B", 500), (REBAR_MAP["HRB500"]["en"], REBAR_MAP["HRB500"]["fyk"]))
        self.assertEqual("Y1860", PRESTRESS_MAP["D15.2-7（1860）"]["en"])
        self.assertEqual(1860, PRESTRESS_MAP["D15.2-7（1860）"]["fpk"])
        self.assertEqual(140.0, PRESTRESS_MAP["D15.2-7（1860）"]["area_mm2"])


class InstalledConversionTests(unittest.TestCase):
    directory = Path(os.getenv("FAMIDAS_DESIGNER_EXAMPLES",
                               "D:/Program Files/Tonghao/方案设计师V2026企业版/Example"))

    def project(self, name):
        matches = list(self.directory.rglob(name))
        if not matches:
            self.skipTest("未安装含实际 V4 导出的方案设计师示例")
        f = matches[0]
        p = import_project(f.name, f.read_bytes())
        return p, build_model(p)

    def test_box_girder_dead_load_closed_loop(self):
        p, m = self.project("等高通用箱梁2.json")
        en, info = convert(p, m)
        self.assertEqual("famidas-euro/1", en["schema"])
        self.assertEqual("EUROCODE", en["standard"])
        # Concrete mapped to EN cylinder class, not the Chinese cube grade.
        conc = [x for x in en["materials"] if x["type"] == "concrete"]
        self.assertTrue(conc)
        self.assertTrue(all(x["fck_mpa"] < 50 for x in conc if x["source_grade"] == "C50"))
        # Supports merged per node from the final stage, six-bit restraints.
        self.assertTrue(en["supports"])
        self.assertTrue(all(len(s["restraint"]) == 6 for s in en["supports"]))
        nodes = {s["node"] for s in en["supports"]}
        self.assertEqual(len(nodes), len(en["supports"]))  # one merged support per node
        # Dead load cases produced from stage linear loads + self weight.
        self.assertTrue(any(c["type"] == "self_weight" for c in en["load_cases"]))
        self.assertTrue(any(c["type"] == "uniform" for c in en["load_cases"]))
        # Downstream pipeline consumes the EN domain without hard blockers.
        em = build_model(en)
        rules = design(en, em, standard="EUROCODE")
        self.assertEqual([], rules["errors"])
        self.assertTrue(rules["combinations"])
        plan = build_plan(en, em, rules)
        self.assertEqual([], plan["blockers"])
        self.assertTrue(any(r["path"] == "/doc/anal" for r in plan["requests"]))
        # Caveats are notes, not blockers.
        self.assertTrue(en["conversion_notes"])
        self.assertEqual([], en["issues"])

    def test_conversion_requires_v4(self):
        p = import_project("demo.json", (Path(__file__).resolve().parents[1] / "examples/demo.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "bridge-doctor-v4"):
            convert(p, build_model(p))


class RealProjectConversionTests(unittest.TestCase):
    file = Path(r"D:/WorkDocuments/ZJIC/B.PROJECTS/17.柬埔寨湄公河大桥/20260828校审记录单与图纸改动/"
                r"20260901金银岛中桥/20260901/构件计算/左幅/2 静力计算/等高通用箱梁1.json")

    def setUp(self):
        if not self.file.is_file():
            self.skipTest("金银岛中桥左幅 V4 导出不在本机")
        self.p = import_project(self.file.name, self.file.read_bytes())
        self.m = build_model(self.p)

    def test_full_eurocode_conversion(self):
        en, info = convert(self.p, self.m)
        # 3 profiles × 8 layouts = 24 tendons, faithful vertical drape.
        self.assertEqual(24, len(en["tendons"]))
        profz = en["tendons"][0]["midas"]["profile"]["PROFZ"]
        self.assertEqual(-300.0, profz[0]["PT"][1])
        self.assertEqual(-1550.0, profz[1]["PT"][1])
        self.assertEqual(30000.0, profz[0]["RADIUS"])
        self.assertEqual(2520.0, en["tendons"][0]["midas"]["property"]["AREA"])
        # Prestress + LM1 moving load present.
        kinds = {c["name"]: c for c in en["load_cases"]}
        self.assertIn("P", kinds)
        self.assertEqual("MV", kinds["LM1"]["analysis"])
        self.assertEqual(4, len(kinds["LM1"]["lanes"]))
        em = build_model(en)
        rules = design(en, em, standard="EUROCODE")
        self.assertEqual([], rules["errors"])
        self.assertTrue(any(c["family"] == "ULS" for c in rules["combinations"]))
        plan = build_plan(en, em, rules)
        self.assertEqual([], plan["blockers"])
        paths = {r["path"] for r in plan["requests"]}
        self.assertTrue({"/db/tdnt", "/db/tdna", "/db/tdpl", "/db/llan", "/db/mvhl"} <= paths)

    def test_dead_load_only_option(self):
        en, _ = convert(self.p, self.m, options={"prestress": False, "traffic": False})
        self.assertEqual([], en["tendons"])
        self.assertFalse(any(c["name"] == "LM1" for c in en["load_cases"]))
        plan = build_plan(en, build_model(en), design(en, build_model(en), standard="EUROCODE"))
        self.assertEqual([], plan["blockers"])


if __name__ == "__main__":
    unittest.main()