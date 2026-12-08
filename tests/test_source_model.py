import os
from pathlib import Path
import unittest

from backend.famidas.geometry import polygon_properties, section_expression
from backend.famidas.model import build_model
from backend.famidas.section_export import section_at, section_dxf
from backend.famidas.source import import_project


ROOT = Path(__file__).resolve().parents[1]


def demo():
    return import_project("demo.json", (ROOT/"examples/demo.json").read_bytes())


class SourceAndModelTests(unittest.TestCase):
    def test_handbook_mesh_and_stiffness(self):
        p = demo()
        p["supports"][2] = {"id":3, "station_m":28, "pad":{"area_m2":0.24, "rubber_thickness_m":0.06,
                            "shear_modulus_kN_m2":900, "effective_compression_modulus_kN_m2":500000}}
        p["reinforcement"][0]["start_m"] = 3.7
        m = build_model(p)
        self.assertIn(3.7,[n["x"] for n in m["nodes"]])
        self.assertEqual([],m["issues"])
        self.assertEqual([3600,3600,2000000,0,0,0],m["supports"][2]["spring"])
        self.assertAlmostEqual(1.2*1.35**3/12, m["sections"][0]["iy_m4"])
        self.assertAlmostEqual(sum(e["end_m"]-e["start_m"] for e in m["elements"]),40)
        self.assertTrue(all(e["end_m"]-e["start_m"]<=1.001 for e in m["elements"]
                            if 10<=(e["end_m"]+e["start_m"])/2<=14))

    def test_connection_on_eccentric_support_and_rank(self):
        p = demo()
        p["connections"] = [{"id":1,"station_m":0,"type":"rigid","offset_m":[0, -0.5, -0.9]}]
        p["supports"][0]["connection_id"] = 1
        m = build_model(p)
        self.assertEqual(m["nodes"][-1]["id"],m["supports"][0]["node"])
        self.assertEqual(1,m["connections"][0]["i"])
        self.assertEqual(-0.5,m["nodes"][-1]["y"])
        for support in p["supports"]:
            support["restraint"] = "001000"
        self.assertTrue(build_model(p)["issues"])

    def test_discontinuous_zone_and_input_diagnostics(self):
        p = demo()
        p["section_zones"] = [{"start_m":0,"end_m":10,"section_id":1},{"start_m":12,"end_m":40,"section_id":1}]
        with self.assertRaisesRegex(ValueError,"连续覆盖"):
            build_model(p)
        for file,content in (("bridge.bdn",b"PK"), ("unknown.json",b'{}'),("bad.json",b'{"name":1,"name":2}')):
            with self.subTest(file=file), self.assertRaises(ValueError):
                import_project(file,content)

    def test_section_with_hole_and_bounded_arithmetic(self):
        outer = [[-2,-1],[2,-1],[2,1],[-2,1]]
        inner = [[-1,-0.5],[1,-0.5],[1,0.5],[-1,0.5]]
        for points in (inner,inner[::-1]):
            props = polygon_properties([{"points":outer},{"points":points,"hole":True}])
            self.assertEqual(props["area_m2"],6)
            self.assertAlmostEqual(props["iy_m4"],(4*2**3-2)/12)
        self.assertEqual(section_expression("sqrt(W*W)+5", {"W":12}),17)
        with self.assertRaises(ValueError):
            section_expression("open('data')", {})
        dxf = section_dxf(build_model(demo())["sections"][0])
        self.assertIn(b"-1350\r\n",dxf)
        self.assertIn(b"POLYLINE\r\n",dxf)


class InstalledV4Tests(unittest.TestCase):
    """Run with the vendor-supplied projects when that installation is available."""
    directory = Path(os.getenv("FAMIDAS_DESIGNER_EXAMPLES","D:/Program Files/Tonghao/方案设计师V2026企业版/Example"))

    def project(self,name):
        matches = list(self.directory.rglob(name))
        if not matches:
            self.skipTest("未安装含实际 V4 导出的方案设计师示例")
        f = matches[0]
        return import_project(f.name, f.read_bytes())

    def test_prestressed_edge_and_interior_girders(self):
        p = self.project("小箱梁1-静力计算模型(单梁法).json")
        self.assertEqual((174,172,39,84),tuple(len(p[k]) for k in ("nodes","elements","reinforcement","tendons")))
        s = p["sections"][0]
        self.assertEqual("box",s["type"])
        self.assertEqual(87,len(s["profile_samples"]))
        self.assertAlmostEqual(3.55,s["width_m"])
        self.assertAlmostEqual(1.2,s["height_m"])
        self.assertAlmostEqual(1.38525812,s["area_m2"])
        self.assertEqual([False,True],[r["hole"] for r in s["rings"]])
        self.assertEqual([5,1395.0],[p["tendons"][0][k] for k in ("strands","jacking_stress_mpa")])
        self.assertEqual(0.14,p["tendons"][0]["vertical_control_points"][0]["station_m"])
        self.assertEqual(2, len(section_at(s, 10)["rings"]))
        self.assertTrue(p["issues"])

    def test_cast_in_place_transverse_member_topology(self):
        p = self.project("等高通用箱梁2.json")
        self.assertEqual((209,204,64,0,33),tuple(len(p[k]) for k in ("nodes","elements","reinforcement","tendons","sections")))
        self.assertEqual(4,len(p["model_relations"]))
        p4 = [e for e in p["elements"] if e["member"]=="P4"]
        self.assertEqual(32,len(p4))
        self.assertEqual(0.0,p4[0]["start_m"])
        self.assertNotEqual(p4[0]["source_section_start"],p4[0]["source_section_end"])
        s = p["sections"][0]
        self.assertEqual(2,sum(r["hole"] for r in s["rings"]))
        self.assertNotAlmostEqual(section_at(s,0.6)["area_m2"],section_at(s,15.0)["area_m2"])
        self.assertTrue(all(s["node"] is not None for s in p["supports"]))
        # The source actions are now read faithfully from the operation block
        # and the construction stages, each tagged with the source standard so
        # that no JTG traffic model is silently treated as a Eurocode one.
        self.assertGreater(len(p["load_cases"]), 0)
        self.assertTrue(all(c["source_standard"] == "JTG 2018" for c in p["load_cases"]))
        traffic = [c for c in p["load_cases"] if c["action"] == "traffic_lm1"]
        for case in traffic:
            self.assertIn("不能直接沿用原值", case["note"])


class SourcePackageTests(unittest.TestCase):
    def test_portable_real_project(self):
        path = ROOT/"examples/金银岛中桥-目录采集.json"
        p = import_project(path.name,path.read_bytes())
        m = build_model(p)
        self.assertEqual(48,len(m["tendons"]))
        self.assertEqual(336,sum(len(s["tendon_points"]) for s in p["section_observations"]))
        self.assertEqual([18]*48, [s["strands"] for s in p["tendons"]])
        self.assertEqual(131,sum(len(o["lines"]) for o in p["qbim_objects"]))
        self.assertEqual(4,sum(s["type"]=="drawing_outline" for s in p["sections"]))
        for section in p["sections"]:
            if section["type"] == "drawing_outline":
                self.assertAlmostEqual(2,section["height_m"])
        self.assertEqual(46,sum(r["type"]=="quantity_only" for r in m["reinforcement"]))
        self.assertTrue(all(r["sha256"] for r in p["evidence_files"]))
        self.assertTrue(m["issues"])


if __name__ == "__main__":
    unittest.main()
