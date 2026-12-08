"""Tests for the whole-bridge assembly and the work plane transformation."""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from famidas.assembly.bridge import align_girder, build_bridge, connect_bearings, merge
from famidas.ingest.workplane import degenerate_axis, interpolate, is_custom_plane
from famidas.source import import_project

BASE = Path("D:/WorkDocuments/ZJIC/B.PROJECTS/17.柬埔寨湄公河大桥/"
            "20260828校审记录单与图纸改动/20260901金银岛中桥/20260901/构件计算")


def load(rel):
    path = BASE / rel
    if not path.exists():
        raise unittest.SkipTest("金银岛中桥工程文件不可用")
    return import_project(path.name, path.read_bytes())


class WorkPlaneTests(unittest.TestCase):
    def setUp(self):
        self.abutment = load("左幅/2 静力计算/薄壁桥台1-静力计算模型.json")

    def _line(self, name):
        import json
        raw = json.loads((BASE / "左幅/2 静力计算/薄壁桥台1-静力计算模型.json")
                         .read_text(encoding="utf-8-sig"))
        lines = raw["modelList"][0]["bridgeModel"]["controlLines"]
        return next(line for line in lines if line["name"] == name)

    def test_custom_plane_is_detected(self):
        self.assertTrue(is_custom_plane(self._line("薄壁桥台1台帽中心线")))

    def test_transform_matches_the_documented_coordinates(self):
        # Values recorded from the source export for the cap centre line.
        at = interpolate(self._line("薄壁桥台1台帽中心线"))
        start, end = at(0.0), at(at.length)
        for actual, expected in zip(start, (349.748, 15.523, 10.534)):
            self.assertAlmostEqual(expected, actual, places=2)
        for actual, expected in zip(end, (353.272, 0.260, 10.052)):
            self.assertAlmostEqual(expected, actual, places=2)
        self.assertAlmostEqual(15.671, at.length, places=2)

    def test_vertical_wall_line(self):
        at = interpolate(self._line("薄壁桥台1前墙中心线"))
        self.assertAlmostEqual(7.491, at.length, places=2)
        # A vertical member keeps its plan position and rises in Z.
        start, end = at(0.0), at(at.length)
        self.assertAlmostEqual(start[0], end[0], places=3)
        self.assertAlmostEqual(start[1], end[1], places=3)
        self.assertGreater(end[2], start[2])

    def test_no_axis_is_degenerate_in_this_export(self):
        for name in ("薄壁桥台1台帽中心线", "薄壁桥台1前墙中心线",
                     "薄壁桥台1左中心线", "薄壁桥台1虚拟桥面中心线"):
            self.assertIsNone(degenerate_axis(self._line(name)))


class AssemblyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.girder = load("左幅/2 静力计算/等高通用箱梁1.json")
        cls.abutment1 = load("左幅/2 静力计算/薄壁桥台1-静力计算模型.json")
        cls.abutment2 = load("左幅/2 静力计算/桩柱式桥台2-静力计算模型.json")
        cls.bridge = build_bridge(cls.girder, [cls.abutment1, cls.abutment2])

    def test_members_are_merged_without_id_collisions(self):
        ids = [n["id"] for n in self.bridge["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        element_ids = [e["id"] for e in self.bridge["elements"]]
        self.assertEqual(len(element_ids), len(set(element_ids)))

    def test_member_count_is_the_sum_of_the_parts(self):
        total = sum(m["nodes"] for m in self.bridge["members"])
        # The girder is realigned in place, so no node is added by the merge.
        self.assertEqual(total, len([n for n in self.bridge["nodes"]
                                     if n.get("submodel") != "支座"]))

    def test_span_is_not_scaled(self):
        alignment = self.bridge["alignment"]
        self.assertEqual(1.0, alignment["scale"])
        self.assertAlmostEqual(41.314, alignment["girder_span_m"], places=2)

    def test_elevation_is_interpolated_not_flattened(self):
        girder_nodes = [n for n in self.bridge["nodes"]
                        if n.get("submodel") == "等高通用箱梁1"]
        heights = {round(n["z"], 3) for n in girder_nodes}
        self.assertGreater(len(heights), 5)
        self.assertAlmostEqual(11.391, min(heights), places=2)
        self.assertAlmostEqual(12.401, max(heights), places=2)

    def test_bearing_links_are_created_and_unique(self):
        links = self.bridge["bearing_links"]
        self.assertGreater(len(links), 0)
        keys = [l["key"] for l in links]
        self.assertEqual(len(keys), len(set(keys)))

    def test_bearing_stiffness_enters_the_model(self):
        for link in self.bridge["bearing_links"]:
            self.assertEqual(6, len(link["stiffness"]))
            self.assertGreater(link["stiffness"][2], 0.0)
        self.assertIn("bearing", self.bridge)
        self.assertGreater(self.bridge["bearing"]["stiffness"][2], 0.0)

    def test_model_is_json_serialisable(self):
        import json
        json.dumps(self.bridge, ensure_ascii=False, allow_nan=False)

    def test_alignment_is_reported_as_an_assumption(self):
        self.assertTrue(any("须与设计图核对" in issue for issue in self.bridge["issues"]))


if __name__ == "__main__":
    unittest.main()
