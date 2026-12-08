import math
import unittest
from pathlib import Path

from backend.famidas.euro import design
from backend.famidas.model import build_model
from backend.famidas.report import render_report
from backend.famidas.source import import_project
from backend.famidas.verification import cracked_stress, rectangular_resistance, shear_resistance


def example():
    file = Path(__file__).resolve().parents[1] / "examples" / "demo.json"
    p = import_project(file.name, file.read_bytes())
    return p, build_model(p)


class CombinationTests(unittest.TestCase):
    def test_jrc_gr1a_and_temperature(self):
        cases = [{"name": "G", "kind": "permanent"}] + [
            {"name": name,"kind":"variable","action":action}
            for name,action in (("TS","traffic_ts"),("UDL","traffic_udl"),("T","temperature"))]
        result = design({"load_cases":cases},{})
        self.assertEqual(result["errors"],[])
        def matches(family, leading, expected):
            return any(c["family"]==family and c["leading"]==leading and
                       {t["case"]:t["factor"] for t in c["terms"]}==expected for c in result["combinations"])
        self.assertTrue(matches("ULS","T",{"G":1.35,"TS":1.0125,"UDL":.54,"T":1.5}))
        self.assertTrue(matches("ULS","gr1a",{"G":1.0,"TS":1.35,"UDL":1.35,"T":.9}))
        self.assertTrue(matches("SLS-FREQ","gr1a",{"G":1,"TS":.75,"UDL":.4,"T":.5}))
        self.assertTrue(matches("SLS-QP",None,{"G":1,"T":.5}))
        self.assertFalse(any(("TS" in {t["case"] for t in c["terms"]}) !=
                             ("UDL" in {t["case"] for t in c["terms"]}) for c in result["combinations"]))

    def test_lm1_uses_coincident_vehicles_and_distinct_representations(self):
        cases=[{"name":"G","kind":"permanent"},{"name":"L","kind":"variable","action":"traffic_lm1","analysis":"MV"},
               {"name":"T","kind":"variable","action":"temperature"}]
        rules=design({"load_cases":cases},{})
        self.assertFalse(rules["errors"])
        t=[term for combo in rules["combinations"] for term in combo["terms"] if term["case"]=="L"]
        self.assertEqual({x["representation"] for x in t},{"characteristic","accompanying","frequent"})
        self.assertEqual({x["factor"] for x in t},{1.0,1.35})
        self.assertFalse(any(x["case"]=="L" for c in rules["combinations"] if c["family"]=="SLS-QP" for x in c["terms"]))
        cases.append({"name":"other","kind":"variable","action":"traffic_udl","analysis":"MV"})
        self.assertTrue(design({"load_cases":cases},{})["errors"])

    def test_split_equations_same_source_and_mutually_exclusive_branches(self):
        cases=[{"name":n,"kind":"permanent","permanent_source":"same"} for n in ("G1","G2")]
        cases.extend({"name":n,"kind":"variable","action":"temperature"} for n in ("hot","cold"))
        rules=design({"load_cases":cases,"design_profile":{"equation":"6.10a/b"}},{})
        self.assertFalse(rules["errors"])
        self.assertTrue(any(c["equation"]=="6.10b" and c["terms"][0]["factor"]==1.1475 for c in rules["combinations"]))
        for combo in rules["combinations"]:
            coef={t["case"]:t["factor"] for t in combo["terms"]}
            self.assertEqual(coef["G1"],coef["G2"])
            self.assertFalse("hot" in coef and "cold" in coef)

    def test_wind_traffic_cap_and_bad_actions_fail_atomically(self):
        cases=[{"name":"wind","kind":"variable","action":"wind"},
               {"name":"traffic","kind":"variable","action":"traffic_ts"}]
        self.assertTrue(design({"load_cases":cases},{})["errors"])
        cases[0]["traffic_wind_cap_ratio"]=.4
        supported=design({"load_cases":cases},{})
        self.assertTrue(any(c["leading"]=="gr1a" and {t["case"]:t["factor"] for t in c["terms"]}.get("wind")==.6
                            for c in supported["combinations"] if c["family"]=="ULS"))
        cases[0]["gamma_q"]=float("nan")
        failed=design({"load_cases":cases},{})
        self.assertEqual(failed["combinations"],[])
        self.assertTrue(failed["errors"])

    def test_foreign_code_schedules_are_separate(self):
        p,m=example()
        # The Chinese package now builds JTG 3362-2018 combinations itself:
        # gamma_0 = 1,1 with the permanent factor 1,2 and the variable 1,4.
        china=design(p,m,standard="CHINA")
        self.assertFalse(china["errors"])
        self.assertEqual(china["standard"],"CHINA")
        basic=next(c for c in china["combinations"] if c["family"]=="ULS")
        factors={t["case"]:t["factor"] for t in basic["terms"]}
        self.assertAlmostEqual(1.32,factors["G1"])
        self.assertAlmostEqual(1.54,factors["Q1"])
        # A project supplied schedule still takes precedence for AASHTO.
        spec={"name":"STR-A","family":"STR","terms":[{"case":"G1","factor":1.25},{"case":"Q1","factor":1.75}]}
        p["code_packages"]={"AASHTO":{"edition":"项目版次","reference":"组合表 A","combinations":[spec]}}
        d=design(p,m,standard="ASSHTO")
        self.assertFalse(d["errors"])
        self.assertEqual([t["factor"] for t in d["combinations"][0]["terms"]],[1.25,1.75])
        self.assertEqual(d["checks"],[])
        spec["terms"][0]["case"]="undefined"
        self.assertTrue(design(p,m,standard="AASHTO")["errors"])


class CheckAndReportTests(unittest.TestCase):
    def test_jrc_5_2_2_5_characteristic_stresses(self):
        # Above the steel girder, JRC §5.2.2.5 reports 15.6 and 344 MPa.
        self.assertEqual(round(cracked_stress(1000,360,1848,5.9,204)["sigma_c_mpa"],1),15.6)
        self.assertEqual(round(cracked_stress(1000,360,1848,15,204)["sigma_s_mpa"]),344)

    def test_resistance_equilibrium_and_cutoffs(self):
        project,model=example()
        sec,mat=model["sections"][0],model["materials"][0]
        got=rectangular_resistance(project,sec,mat,1,"bottom")
        force=12*math.pi*25**2/4*500/1.15
        x=force/(.8*1200*(.85*35/1.5))
        self.assertAlmostEqual(got["resistance_kNm"],force*(1260-.4*x)/1e6)
        initial=project["reinforcement"][0]
        initial["end_m"]=8
        project["reinforcement"].append(dict(initial,id=99,start_m=8,end_m=40,count=6))
        self.assertAlmostEqual(rectangular_resistance(project,sec,mat,8,"bottom")["area_mm2"],6*math.pi*25**2/4)
        project["tendons"]=[{"id":1}]
        with self.assertRaises(ValueError):
            rectangular_resistance(project,sec,mat,8,"bottom")

    def test_shear_and_complete_point_results(self):
        p,m=example()
        s=p["sections"][0]
        s["shear_design"]={"reference":"设计参数表","bw_mm":1200,"z_mm":1000,
                           "asw_mm2":200,"spacing_mm":100,"fywk_mpa":500,"cot_theta":2}
        v=shear_resistance(p,s,p["materials"][0])
        self.assertAlmostEqual(v["vrds_kN"],200/100*1000*500/1.15*2/1000)
        d=design(p,m)
        names=[c["name"] for c in d["combinations"] if c["family"]=="ULS"]
        table={"FORCE":"N","DIST":"mm","HEAD":["Elem","Load","Part","Moment-y","Shear-z","Axial","Torsion","Moment-z"],
               "DATA":[[1,n+"(CB)","I[1]",-1000e6,500e3,0,0,0] for n in names]}
        r={"tables":{"beam_forces":table}}
        checks=design(p,m,r)["checks"]
        self.assertEqual(checks[0]["status"],"满足")
        self.assertEqual(checks[0]["demand"],-1000)
        self.assertEqual(checks[1]["demand"],500)
        table["DATA"].pop()
        self.assertEqual(design(p,m,r)["checks"][0]["status"],"组合不全")
        table["DATA"][0][5]=100e3
        self.assertEqual(design(p,m,r)["checks"][0]["status"],"待专项验算")

    def test_relative_deflection_and_untrusted_text(self):
        p,m=example()
        n=[node["id"] for node in m["nodes"] if node["station_m"] in (0,6,12)]
        d=design(p,m)
        qp=[c["name"] for c in d["combinations"] if c["family"]=="SLS-QP"]
        p["deflection_checks"]=[dict(name="挠度",left_node=n[0],node=n[1],right_node=n[2],
                                     family="SLS-QP",source="项目限值",limit_mm=8)]
        disp={"DIST":"m","HEAD":["Node","Load","DZ"],"DATA":[[i,c+"(CB)",val] for c in qp
              for i,val in zip(n,[-.001,-.012,-.003])]}
        result={"tables":{"displacements":disp}}
        p["name"]="<script>alert(1)</script>"
        rule=design(p,m,result)
        point=rule["checks"][-1]
        self.assertEqual(point["status"],"超限")
        self.assertAlmostEqual(point["ratio"],1.25)
        html=render_report(p,m,rule,result)
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertIn("尚无 MIDAS 求解回传",render_report(p,m,d))


if __name__ == "__main__":
    unittest.main()
