"""Tests for the whole-bridge loads, combinations and boundary conditions."""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from famidas.assembly.bridge import add_foundation_restraints, build_bridge
from famidas.assembly.project import discover, summarise
from famidas.solver.bridge_loads import load_tables
from famidas.solver.bridge_run import build_full_plan
from famidas.solver.combinations import build_combinations, classify, describe_generation
from famidas.source import import_project

BASE = Path("D:/WorkDocuments/ZJIC/B.PROJECTS/17.柬埔寨湄公河大桥/"
            "20260828校审记录单与图纸改动/20260901金银岛中桥/20260901/构件计算")


def bridge():
    if not BASE.exists():
        raise unittest.SkipTest("金银岛中桥工程文件不可用")
    return discover(BASE)[0]["bridge"]


class DiscoveryTests(unittest.TestCase):
    def test_both_carriageways_are_found(self):
        if not BASE.exists():
            self.skipTest("金银岛中桥工程文件不可用")
        entries = discover(BASE)
        self.assertEqual(2, len(entries))
        self.assertEqual({"左幅", "右幅"}, {e["carriageway"] for e in entries})

    def test_each_bridge_has_a_girder_and_two_abutments(self):
        b = bridge()
        roles = [m["role"] for m in b["members"]]
        self.assertEqual(1, roles.count("superstructure"))
        self.assertEqual(2, roles.count("substructure"))

    def test_summary_names_every_member(self):
        b = bridge()
        text = summarise([{"carriageway": "测试", "bridge": b, "errors": []}])
        for member in b["members"]:
            self.assertIn(member["name"], text)


class GeometryTests(unittest.TestCase):
    def test_members_share_one_coordinate_system(self):
        b = bridge()
        xs = [n["x"] for n in b["nodes"]]
        zs = [n["z"] for n in b["nodes"]]
        # A member left in its own local frame would sit near the origin.
        self.assertGreater(min(xs), 300.0)
        self.assertGreater(min(zs), 0.0)

    def test_span_is_not_scaled(self):
        b = bridge()
        self.assertEqual(1.0, b["alignment"]["scale"])
        self.assertAlmostEqual(41.2, b["alignment"]["girder_span_m"], delta=0.5)

    def test_elevation_is_interpolated(self):
        b = bridge()
        girder = [n for n in b["nodes"]
                  if n.get("submodel") in b["superstructure_submodels"]]
        heights = {round(n["z"], 3) for n in girder}
        self.assertGreater(len(heights), 5)


class BoundaryTests(unittest.TestCase):
    def test_every_substructure_group_reaches_a_restraint(self):
        b = bridge()
        restrained = {s["node"] for s in b["supports"]
                      if str(s.get("source", "")).startswith("assembly")}
        self.assertTrue(restrained)
        # No substructure node may be left without a path to a restraint.
        adjacency = {}
        for element in b["elements"]:
            adjacency.setdefault(element["i"], set()).add(element["j"])
            adjacency.setdefault(element["j"], set()).add(element["i"])
        for link in b["connections"]:
            if link.get("i") is not None and link.get("j") is not None:
                adjacency.setdefault(link["i"], set()).add(link["j"])
                adjacency.setdefault(link["j"], set()).add(link["i"])
        for link in b["bearing_links"]:
            adjacency.setdefault(link["i"], set()).add(link["j"])
            adjacency.setdefault(link["j"], set()).add(link["i"])
        girder = set(b["superstructure_submodels"])
        seen, floating = set(), []
        for node in b["nodes"]:
            if node["id"] in seen or node.get("submodel") in girder:
                continue
            group, stack = [], [node["id"]]
            seen.add(node["id"])
            while stack:
                current = stack.pop()
                group.append(current)
                for neighbour in adjacency.get(current, ()):
                    if neighbour not in seen:
                        seen.add(neighbour)
                        stack.append(neighbour)
            if not any(n in restrained for n in group):
                floating.append(group)
        self.assertEqual([], floating, "存在未约束的下部结构组")

    def test_rigid_link_slaves_are_unique(self):
        b = bridge()
        plan = build_full_plan(b)
        slaves = []
        for request in plan["requests"]:
            if request["path"] != "/db/rigd":
                continue
            for record in request["body"]["Assign"].values():
                for item in record["ITEMS"]:
                    slaves.extend(item["S_NODE"])
        self.assertEqual(len(slaves), len(set(slaves)), "刚性连接从节点重复")

    def test_bearing_links_are_elastic(self):
        b = bridge()
        plan = build_full_plan(b)
        links = [r for r in plan["requests"] if r["path"] == "/db/elnk"]
        self.assertTrue(links)
        for request in links:
            for record in request["body"]["Assign"].values():
                # Civil discards a link record without the distance ratio.
                self.assertIn("DR", record)
                self.assertEqual(6, len(record["SDR"]))

    def test_settlement_is_applied_at_a_supported_node(self):
        b = bridge()
        db, _, _ = load_tables(b, [], [])
        if not db["SDSP"]:
            self.skipTest("本桥无沉降工况")
        restrained = {s["node"] for s in b["supports"]
                      if str(s.get("source", "")).startswith("assembly")}
        for node in db["SDSP"]:
            self.assertNotIn(int(node), restrained)


class LoadTests(unittest.TestCase):
    def test_self_weight_is_a_permanent_action(self):
        self.assertEqual("permanent", classify({"name": "SW"})[0])
        self.assertEqual("permanent", classify({"name": "G1", "kind": "permanent"})[0])
        self.assertEqual("variable", classify({"name": "T", "kind": "variable",
                                               "action": "temperature"})[0])

    def test_loads_are_written_and_gaps_reported(self):
        b = bridge()
        db, names, skipped = load_tables(b, [], [])
        self.assertIn("SW", names)
        self.assertGreater(len(names), 5)
        self.assertTrue(db["BMLD"])
        self.assertTrue(db["ETMP"])
        # An action the source cannot supply is reported, never guessed.
        self.assertTrue(skipped)
        self.assertTrue(any("需要荷载定义" in s for s in skipped))

    def test_combinations_only_reference_written_cases(self):
        b = bridge()
        db, names, _ = load_tables(b, [], [])
        by_name = {c.get("name"): c for c in b["load_cases"]}
        cases = []
        for name in names:
            case = dict(by_name.get(name, {"name": name, "kind": "permanent"}))
            case["name"] = name
            cases.append(case)
        combos = build_combinations(cases)
        self.assertTrue(combos)
        written = set(names)
        for combo in combos:
            for term in combo["terms"]:
                self.assertIn(term["case"], written)

    def test_permanent_factor_in_basic_combination(self):
        combos = build_combinations([
            {"name": "SW", "kind": "permanent"},
            {"name": "T", "kind": "variable", "action": "temperature"}])
        uls = next(c for c in combos if c["family"] == "ULS")
        factors = {t["case"]: t["factor"] for t in uls["terms"]}
        self.assertAlmostEqual(1.35, factors["SW"])
        self.assertAlmostEqual(1.50, factors["T"])

    def test_generation_conflict_is_described(self):
        text = describe_generation("EUROCODE")
        self.assertIn("2023", text["workbench"])
        self.assertIn("Eurocode2-2:05", text["civil"])


class PlanTests(unittest.TestCase):
    def test_plan_has_no_blockers(self):
        b = bridge()
        plan = build_full_plan(b)
        self.assertEqual([], plan["blockers"])

    def test_plan_ends_with_analysis_and_tables(self):
        b = bridge()
        plan = build_full_plan(b)
        paths = [r["path"] for r in plan["requests"]]
        self.assertEqual("/ope/projectstatus", paths[0])
        self.assertIn("/doc/anal", paths)
        self.assertGreaterEqual(paths.count("/post/table"), 3)
        # The result tables have to come after the analysis.
        self.assertLess(paths.index("/doc/anal"), paths.index("/post/table"))

    def test_plan_is_json_serialisable(self):
        import json
        b = bridge()
        json.dumps(build_full_plan(b), ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
