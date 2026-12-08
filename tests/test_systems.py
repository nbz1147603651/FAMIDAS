"""The structural system recognition and the bearing layout.

The systems are the ones of 方案设计师: the superstructure modules, the pier
modules, the abutment modules and the foundation modules. The bearing layout
is the one a continuous bridge needs: one fixed bearing, guided bearings at
the intermediate supports and expansion bearings at the ends.
"""
import unittest

from famidas import systems


def bridge(members, nodes=None, links=None):
    return {"members": members, "nodes": nodes or [], "bearing_links": links or []}


class RecognitionTests(unittest.TestCase):
    def test_the_superstructure_is_recognised_from_its_name(self):
        result = systems.recognise_superstructure(["等高通用箱梁-左幅"])
        self.assertEqual("PSC_BOX_GIRDER", result["key"])
        self.assertIn("箱梁", result["reasons"][0])

    def test_a_variable_depth_box_girder_is_a_cantilever_system(self):
        result = systems.recognise_superstructure(["变高箱梁（悬浇）"])
        self.assertEqual("PSC_BOX_CANTILEVER", result["key"])

    def test_a_hollow_slab_is_recognised(self):
        result = systems.recognise_superstructure(["空心板"])
        self.assertEqual("RC_HOLLOW_SLAB", result["key"])

    def test_an_unknown_superstructure_is_reported(self):
        result = systems.recognise_superstructure(["某某构件"])
        self.assertEqual("UNKNOWN", result["key"])
        self.assertTrue(result["reasons"])

    def test_the_piers_are_recognised(self):
        piers, abutments, foundations = systems.recognise_substructure(
            ["L形盖梁柱式墩", "桩柱台", "承台桩基础"])
        self.assertEqual("PIER_CAP_L", piers[0]["key"])
        self.assertEqual("ABUTMENT_PILE_COLUMN", abutments[0]["key"])
        # The pile column abutment carries its own piles, so the foundation
        # is known even without a separate foundation member.
        keys = {item["key"] for item in foundations}
        self.assertIn("FOUNDATION_PILE_COLUMN", keys)
        self.assertIn("FOUNDATION_PILE_CAP", keys)

    def test_the_whole_bridge_is_recognised_with_its_gaps(self):
        result = systems.recognise(bridge([
            {"name": "小箱梁", "role": "superstructure"},
            {"name": "T型盖梁柱式墩", "role": "substructure"}]))
        self.assertEqual("PSC_SMALL_BOX", result["superstructure"]["key"])
        self.assertEqual(1, len(result["piers"]))
        self.assertFalse(result["gaps"])

    def test_a_bridge_without_a_recognised_system_reports_the_gap(self):
        result = systems.recognise(bridge([{"name": "构件", "role": "superstructure"}]))
        self.assertTrue(result["gaps"])


class BearingLayoutTests(unittest.TestCase):
    def _links(self, count):
        links = [{"id": index, "name": f"支座 {index}", "i": index}
                 for index in range(1, count + 1)]
        nodes = [{"id": index, "x": float(index), "z": 10.0 + index}
                 for index in range(1, count + 1)]
        return nodes, links

    def test_a_single_support_carries_the_fixed_bearing(self):
        nodes, links = self._links(1)
        systems.bearing_scheme(links, nodes)
        self.assertEqual("FIXED", links[0]["bearing_family"])

    def test_a_continuous_bridge_has_one_fixed_bearing(self):
        nodes, links = self._links(4)
        systems.bearing_scheme(links, nodes)
        families = [link["bearing_family"] for link in links]
        self.assertEqual(1, families.count("FIXED"))
        self.assertIn("GUIDED", families)
        self.assertIn("POT", families)

    def test_the_fixed_bearing_goes_to_the_highest_seat(self):
        nodes = [{"id": 1, "x": 0.0, "z": 10.0}, {"id": 2, "x": 30.0, "z": 12.0},
                 {"id": 3, "x": 60.0, "z": 10.5}]
        links = [{"id": index, "name": f"支座 {index}", "i": index} for index in (1, 2, 3)]
        systems.bearing_scheme(links, nodes)
        self.assertEqual("FIXED", links[1]["bearing_family"])

    def test_the_scheme_is_written_in_words(self):
        nodes, links = self._links(3)
        systems.bearing_scheme(links, nodes)
        schemes = [link["bearing_scheme"] for link in links]
        self.assertEqual(1, schemes.count("固定"))
        self.assertIn("导向", schemes)
        self.assertIn("伸缩", schemes)

    def test_the_engineer_can_override_one_support(self):
        from famidas.assembly.bridge import assign_bearing_stiffness
        nodes, links = self._links(3)
        merged = {"nodes": nodes}
        assign_bearing_stiffness(merged, links,
                                 scheme={"支座 1": "POT"},
                                 fixed_at="支座 3")
        families = {link["name"]: link["bearing_family"] for link in links}
        # The named support slides, the named one is fixed and the third
        # follows the automatic rule.
        self.assertEqual("POT", families["支座 1"])
        self.assertEqual("FIXED", families["支座 3"])
        self.assertNotEqual("FIXED", families["支座 2"])

    def test_one_family_for_every_bearing_is_still_possible(self):
        from famidas.assembly.bridge import assign_bearing_stiffness
        nodes, links = self._links(3)
        merged = {"nodes": nodes}
        assign_bearing_stiffness(merged, links, bearing_type="ELASTOMERIC")
        families = {link["bearing_family"] for link in links}
        self.assertEqual({"ELASTOMERIC"}, families)


if __name__ == "__main__":
    unittest.main()
