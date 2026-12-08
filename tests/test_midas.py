import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from famidas.euro import design
from famidas.midas import build_plan, isolated_section_plan, MidasError, run_plan
from famidas.midas_geometry import compare_section_props
from famidas.model import build_model


def prepare(filename="demo.json"):
    p = json.loads((ROOT / "examples" / filename).read_text(encoding="utf-8"))
    m = build_model(p)
    return p, m, design(p, m)


class FakeClient:
    def __init__(self, nodes=0, fail=None):
        self.nodes, self.fail, self.calls = nodes, fail, []

    def request(self, method, path, body=None):
        self.calls.append(path)
        if path == self.fail:
            raise MidasError("求解器连接中断")
        if path == "/ope/projectstatus":
            return {"PROJECTSTATUS": {"DATA": [["Node",self.nodes],["Element",0]],
                                      "DATA_LOAD":[["Static Load Case",0]]}}
        if path == "/doc/saveas":
            Path(body["Argument"]).touch()
        if path == "/ope/sectprop":
            section = build_model(prepare()[0])["sections"][0]
            types = (("Area", "area_m2", "m2"), ("Iyy", "iy_m4", "m4"), ("Izz", "iz_m4", "m4"),
                     ("Asy", "area_m2", "m2"), ("Asz", "area_m2", "m2"), ("Ixx", "j_m4", "m4"))
            return {"SECTPROP": {"1": {"DATA": [[k, section[f], u] for k,f,u in types]}}}
        if path == "/post/table":
            arg = body["Argument"]
            head = ["Index", *arg["COMPONENTS"]]
            return {arg["TABLE_NAME"]: {"FORCE":"kN", "DIST":"m","HEAD":head,
                                       "DATA":[["1"]*len(head)]}}
        return {}


class MidasIntegrationTests(unittest.TestCase):
    def test_lm1_representative_vehicles_and_lane(self):
        p, m, d = prepare("eurocode-lm1.json")
        plan = build_plan(p,m,d)
        self.assertFalse(plan["blockers"])
        assigned = {s["path"]: s["body"]["Assign"] for s in plan["requests"] if s["path"].startswith("/db/")}
        self.assertEqual(set(assigned["/db/mvldeu"]), {"1","2","3"})
        load = assigned["/db/mvhl"]["3"]["VEH_EUROCODE"]
        self.assertEqual(load["UDL_ADJUST_VALUES"], [0.4]*4)
        self.assertEqual(load["TANDEM_ADJUST_VALUES"], [0.75]*3)
        self.assertEqual(len(assigned["/db/llan"]["1"]["LANE_ITEMS"]),len(m["elements"]))
        freq = [c for c in assigned["/db/lcom-gen"].values() if any(t["LCNAME"] == "LM1_F" for t in c["vCOMB"])]
        self.assertTrue(freq)

    def test_partial_data_stops_before_writes(self):
        p,m,d = prepare()
        m["tendons"] = [{"id":1,"name":"P1","points":[[0,0,0]]}]
        plan = build_plan(p,m,d)
        client = FakeClient()
        with tempfile.TemporaryDirectory() as temp, self.assertRaisesRegex(MidasError,"钢束"):
            run_plan(plan,temp,client)
        self.assertFalse(client.calls)

    def test_nondestructive_and_partial_receipts(self):
        plan = build_plan(*prepare())
        with tempfile.TemporaryDirectory() as temp:
            client = FakeClient(nodes=12)
            with self.assertRaisesRegex(MidasError, "已有记录"):
                run_plan(plan,temp,client)
            self.assertEqual(client.calls, ["/ope/projectstatus"])
            client = FakeClient(fail="/db/matl")
            with self.assertRaisesRegex(MidasError, "连接中断"):
                run_plan(plan,temp,client)
            self.assertNotIn("/doc/anal",client.calls)
            receipts = [json.loads(p.read_text(encoding="utf-8")) for p in Path(temp).glob("*/run.json")]
            self.assertTrue(any(r.get("failed_step") == "MATL" for r in receipts))

    def test_live_tables_mandatory_images_optional(self):
        plan = build_plan(*prepare())
        with tempfile.TemporaryDirectory() as temp:
            result = run_plan(plan,temp,FakeClient())
            self.assertEqual(set(result["tables"]), {"beam_forces","reactions","displacements"})
            self.assertFalse(result["images"])
            self.assertTrue(result["warnings"])
            self.assertTrue(Path(result["model_path"]).exists())

    def test_local_uniform_range_and_blocked_ambiguous_ranges(self):
        p,m,d = prepare()
        local = d["load_cases"][1]
        local.update(start_m=0, end_m=2)
        plan = build_plan(p,m,d)
        self.assertFalse(plan["blockers"])
        assigned = next(s["body"]["Assign"] for s in plan["requests"] if s["path"] == "/db/bmld")
        target = {int(k) for k,v in assigned.items() if any(i["LCNAME"] == local["name"] for i in v["ITEMS"])}
        self.assertEqual(target,{e["id"] for e in m["elements"] if e["end_m"] <= 2})
        local.update(start_m=0.12)
        self.assertTrue(build_plan(p,m,d)["blockers"])

    def test_section_review_fails_on_unit_or_stiffness(self):
        with self.assertRaisesRegex(ValueError,"返回单位"):
            compare_section_props({"1":{"Area":1}}, {"SECTPROP":{"1":{"DATA":[["Area",1,"mm2"]]}}})
        p,m,d=prepare()
        plan=isolated_section_plan(m["sections"][0])
        self.assertFalse(plan["blockers"])
        self.assertNotIn("/doc/anal",[s["path"] for s in plan["requests"]])


if __name__ == "__main__":
    unittest.main()
