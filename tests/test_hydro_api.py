"""HTTP surface tests for the hydrology module (no server process needed)."""
import json
import tempfile
import unittest
from pathlib import Path

from backend.famidas.hydro import contracts as C
from backend.famidas.hydro.api import HydroService, handle
from backend.famidas.hydro.envprobe import Environment, Tool
from backend.famidas.hydro.pipeline import Pipeline


class FakeHandler:
    """Minimal stand-in for the workbench request handler."""

    def __init__(self, service, method="GET", body=b"", query=None):
        self.server = type("Server", (), {"hydro": service})()
        self.method = method
        self.query = query or {}
        self._body = body
        self.headers = {"Content-Length": str(len(body))}
        self.sent = []

    def body(self):
        return self._body

    def send_json(self, obj, status=200, filename=None):
        self.sent.append(("json", status, obj))

    def send_bytes(self, data, content_type, status=200, filename=None):
        self.sent.append(("bytes", status, data, content_type))

    def send_file(self, path, content_type, filename=None):
        self.sent.append(("file", 200, Path(path).read_bytes(), content_type))


def ready_environment():
    return Environment(
        qgis_process=Tool("qgis_process", "x", "4.2.3"), python_qgis=Tool("python-qgis", "x", "3.12"),
        hms_cmd=Tool("HEC-HMS.cmd", "x", "4.14"), hms_jython=Tool("jython", "x", "2.7.2"),
        latexmk=Tool("latexmk", "x", "1"), xelatex=Tool("xelatex", "x", "1"),
        grass_algorithms=["grass:r.watershed", "grass:r.water.outlet"])


class StubStage:
    """One stage that writes a file, so the HTTP lifecycle can be exercised."""

    name = "S00_inventory"
    runtime = "backend"
    depends_on = ()
    stop_on_review = False
    outputs = ("result.json",)

    def plan(self, ctx):
        return {"stage": self.name}

    def run(self, ctx):
        ctx.write_json("result.json", {"ok": True})

    def verify(self, ctx):
        return [C.Check("ok", "pass", "")]


class HydroApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.dem = self.root / "dem.tif"
        self.dem.write_bytes(b"not-a-real-raster")
        self.service = HydroService(self.root / "hydro")
        self.service._env = ready_environment()
        self.service._pipeline = Pipeline(self.service.paths, self.service._env, self.service.store, [])

    def payload(self, **config):
        base = {
            "project_id": "demo", "name": "演示", "crs": "EPSG:32633",
            "dem_inputs": [str(self.dem)],
            "hydro": {
                "rainfall": {"mode": "formula", "formula": {"a": 5.818, "b_T": 0.177, "b_D": 0.455,
                                                            "factor": 1.15},
                             "return_periods": [100], "durations_min": [60], "dt_min": 5,
                             "pattern": "uniform", "rain_policy": "formula_full_precision"},
                "loss": {"method": "SCS_CN", "cn_mode": "uniform", "cn": 74, "cn_source": "历史基线",
                         "ia": "auto_0.2S", "impervious_pct": 0},
                "transform": {"method": "SCS_UH", "lag_mode": "table", "lag_table": {"M2": 109},
                              "prf": 484},
                "baseflow": {"method": "none"},
                "control": {"start": "2000-01-01T00:00:00", "duration_h": 36, "dt_min": 1},
            },
            "options": {"stream_threshold_km2": 0.02, "working_resolution_m": None,
                        "outlet_snap_max_m": 50, "temp_dir": None},
        }
        base.update(config)
        return {"config": base, "bridges_csv": "bridge_id,x,y,crs\nM2,500000,4800000,EPSG:32633"}

    def post(self, path, payload, query=None):
        handler = FakeHandler(self.service, "POST", json.dumps(payload).encode(), query)
        handle(handler, "POST", path, query or {})
        return handler.sent[0]

    def get(self, path, query=None):
        handler = FakeHandler(self.service, "GET", b"", query)
        handle(handler, "GET", path, query or {})
        return handler.sent[0]

    def wait_idle(self, run_id, timeout=10.0):
        """The HTTP API always starts runs in a background thread."""
        import time
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = self.service.store.run(run_id)["status"]
            if status != "running":
                time.sleep(0.05)
                return status
            time.sleep(0.05)
        self.fail("运行未在限定时间内结束")

    def test_create_project_and_read_it_back(self):
        kind, status, created = self.post(["projects"], self.payload())
        self.assertEqual(("json", 201), (kind, status))
        self.assertEqual("demo", created["id"])
        _, _, listing = self.get(["projects"])
        self.assertEqual(["demo"], [row["id"] for row in listing["projects"]])
        _, _, detail = self.get(["projects", "demo"])
        self.assertEqual("演示", detail["name"])
        self.assertEqual("S_M2", detail["config"]["bridges"][0]["hms_name"])
        self.assertTrue(self.service.paths.project_file("demo").is_file())

    def test_missing_dem_path_is_rejected(self):
        with self.assertRaises(C.ContractError) as caught:
            self.post(["projects"], self.payload(dem_inputs=[str(self.root / "nope.tif")]))
        self.assertIn("DEM 文件不存在", str(caught.exception))

    def test_cn_source_is_required(self):
        payload = self.payload()
        payload["config"]["hydro"]["loss"]["cn_source"] = "  "
        with self.assertRaises(C.ContractError) as caught:
            self.post(["projects"], payload)
        self.assertIn("cn_source", str(caught.exception))

    def test_bridge_table_is_validated(self):
        payload = self.payload()
        payload["bridges_csv"] = "bridge_id,x,y\nM2,1,2\nM2,3,4"
        with self.assertRaises(C.ContractError) as caught:
            self.post(["projects"], payload)
        self.assertIn("重复", str(caught.exception))

    def test_run_lifecycle_routes(self):
        self.post(["projects"], self.payload())
        kind, status, started = self.post(["projects", "demo", "run"], {})
        self.assertEqual(202, status)
        run_id = started["run_id"]
        self.wait_idle(run_id)
        _, _, state = self.get(["runs", run_id])
        # No stage implementation is registered here: nothing ran, so nothing may
        # be reported as a finished analysis.
        self.assertEqual("blocked", state["status"])
        self.assertEqual([], state["stages"])
        self.assertEqual(16, len(state["missing"]))
        _, _, resumed = self.post(["runs", run_id, "resume"], {})
        self.assertEqual("blocked", resumed["status"])
        with self.assertRaises(ValueError):
            self.post(["runs", run_id, "rerun"], {"stage": "S99_nope"})

    def test_run_with_a_registered_stage_completes(self):
        self.service._pipeline = Pipeline(self.service.paths, self.service._env, self.service.store,
                                          [StubStage()])
        self.post(["projects"], self.payload())
        _, _, started = self.post(["projects", "demo", "run"], {})
        run_id = started["run_id"]
        self.wait_idle(run_id)
        _, _, state = self.get(["runs", run_id])
        self.assertEqual("complete", state["status"])
        self.assertEqual(["S00_inventory"], [row["stage"] for row in state["stages"]])
        self.assertEqual(15, len(state["missing"]))
        _, _, manifest = self.get(["runs", run_id, "manifest", "S00_inventory"])
        self.assertEqual("complete", manifest["status"])

    def test_environment_route_reports_tools_and_stages(self):
        _, _, data = self.get(["env"])
        self.assertEqual(16, len(data["stages"]["order"]))
        self.assertTrue(any(tool["name"] == "HEC-HMS.cmd" for tool in data["tools"]))

    def test_unknown_route_is_not_found(self):
        with self.assertRaises(KeyError):
            self.get(["nope"])

    def test_file_route_refuses_to_escape_the_stage_directory(self):
        self.post(["projects"], self.payload())
        _, _, started = self.post(["projects", "demo", "run"], {})
        run_id = started["run_id"]
        self.wait_idle(run_id)
        with self.assertRaises(ValueError):
            self.get(["runs", run_id, "file", "S01_terrain", "..", "..", "hydro.sqlite3"])

    def test_file_route_serves_stage_artifacts(self):
        self.post(["projects"], self.payload())
        _, _, started = self.post(["projects", "demo", "run"], {})
        run_id = started["run_id"]
        self.wait_idle(run_id)
        layout = self.service.paths.run(run_id)
        layout.ensure_stage("S01_terrain")
        (layout.stage_dir("S01_terrain") / "grid_manifest.json").write_text('{"crs": "EPSG:32633"}',
                                                                             encoding="utf-8")
        kind, status, data, content_type = self.get(["runs", run_id, "file", "S01_terrain",
                                                     "grid_manifest.json"])
        self.assertEqual("file", kind)
        self.assertIn(b"EPSG:32633", data)
        self.assertIn("json", content_type)

    def test_results_route_is_empty_before_the_summary_stage(self):
        self.post(["projects"], self.payload())
        _, _, started = self.post(["projects", "demo", "run"], {})
        run_id = started["run_id"]
        self.wait_idle(run_id)
        _, _, data = self.get(["runs", run_id, "results"])
        self.assertFalse(data["available"])
        self.assertIn("S12", data["reason"])

    def test_results_route_returns_the_report_payload(self):
        self.post(["projects"], self.payload())
        _, _, started = self.post(["projects", "demo", "run"], {})
        run_id = started["run_id"]
        self.wait_idle(run_id)
        layout = self.service.paths.run(run_id)
        layout.ensure_stage("S12_summarise")
        (layout.stage_dir("S12_summarise") / "report_payload.json").write_text(
            json.dumps({"meta": {"project_id": "demo"}, "counts": {"bridges": 1},
                        "statistics": [{"bridge_id": "M2", "Qpeak_m3s": 8.8}],
                        "qa": {"worst": "needs_review",
                               "layers": {"numeric_consistency": [
                                   {"id": "volume_vs_area_pe", "status": "needs_review",
                                    "detail": "偏差 12%"}]}},
                        "envelopes": [], "area_audit": [], "notes": []}, ensure_ascii=False),
            encoding="utf-8")
        _, _, data = self.get(["runs", run_id, "results"])
        self.assertTrue(data["available"])
        self.assertEqual("demo", data["meta"]["project_id"])
        self.assertEqual(8.8, data["statistics"][0]["Qpeak_m3s"])
        # S11's QA layers travel with the payload, so the page can list every
        # pending item and not just the ones S12 produced itself.
        self.assertEqual("needs_review", data["qa"]["worst"])
        self.assertEqual("volume_vs_area_pe",
                         data["qa"]["layers"]["numeric_consistency"][0]["id"])
        self.assertIsNone(data["qa_summary"])
        self.assertFalse(data["report"]["exists"])

    def test_delete_run_and_project(self):
        self.post(["projects"], self.payload())
        _, _, started = self.post(["projects", "demo", "run"], {})
        run_id = started["run_id"]
        self.wait_idle(run_id)
        layout = self.service.paths.run(run_id)
        self.assertTrue(layout.run_dir.is_dir())
        with self.assertRaises(ValueError):
            self.service.pipeline.delete_project("demo")
        handler = FakeHandler(self.service, "DELETE", b"", None)
        handle(handler, "DELETE", ["runs", run_id], {})
        self.assertEqual(200, handler.sent[0][1])
        self.assertFalse(layout.run_dir.is_dir())
        with self.assertRaises(KeyError):
            self.get(["runs", run_id])
        handler = FakeHandler(self.service, "DELETE", b"", None)
        handle(handler, "DELETE", ["projects", "demo"], {})
        self.assertEqual(200, handler.sent[0][1])
        self.assertEqual([], self.get(["projects"])[2]["projects"])

    def test_cancel_is_refused_when_nothing_is_running(self):
        self.post(["projects"], self.payload())
        _, _, started = self.post(["projects", "demo", "run"], {})
        run_id = started["run_id"]
        self.wait_idle(run_id)
        with self.assertRaises(ValueError):
            self.post(["runs", run_id, "cancel"], {})


if __name__ == "__main__":
    unittest.main()
