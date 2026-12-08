"""Contract, numeric kernel, layout and pipeline tests for the hydrology module."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from backend.famidas.hydro import contracts as C
from backend.famidas.hydro import numerics as N
from backend.famidas.hydro.envprobe import Environment, Tool, probe
from backend.famidas.hydro.layout import STAGES, HydroPaths, downstream_of
from backend.famidas.hydro.pipeline import Pipeline, _implementation_digest
from backend.famidas.hydro.processes import Stopped, run_managed, terminate_all
from backend.famidas.hydro.stage import Stage, StageContext
from backend.famidas.hydro.store import HydroStore


def valid_project(**overrides):
    config = C.default_project()
    config.update(project_id="demo", name="演示", crs="EPSG:32633",
                  dem_inputs=["D:/data/dem.tif"],
                  bridges=[{"bridge_id": "M2", "x": 500000, "y": 4800000}])
    config["hydro"]["rainfall"]["formula"] = {"a": 5.818, "b_T": 0.177, "b_D": 0.455, "factor": 1.15}
    config["hydro"]["loss"].update(cn=74, cn_source="历史基线 Rev.0")
    config["hydro"]["transform"].update(lag_table={"M2": 109}, prf=484)
    for key, value in overrides.items():
        config[key] = value
    return config


class ProjectContractTests(unittest.TestCase):
    def test_valid_project_has_no_problems(self):
        self.assertEqual([], C.validate_project(valid_project()))

    def test_cn_source_is_required(self):
        config = valid_project()
        config["hydro"]["loss"]["cn_source"] = ""
        self.assertIn("loss.cn_source 必须写明 CN 的来源（DEM 不能决定 CN）", C.validate_project(config))

    def test_cn_range_and_lag_table(self):
        config = valid_project()
        config["hydro"]["loss"]["cn"] = 120
        config["hydro"]["transform"]["lag_table"] = None
        problems = C.validate_project(config)
        self.assertTrue(any("loss.cn 大于 100" in p for p in problems))
        self.assertTrue(any("lag_table" in p for p in problems))

    def test_tc_formula_requires_method(self):
        config = valid_project()
        config["hydro"]["transform"].update(lag_mode="tc_formula", tc_method=None)
        self.assertTrue(any("tc_method" in p for p in C.validate_project(config)))

    def test_dem_inputs_must_not_be_empty(self):
        self.assertIn("dem_inputs 必须是非空数组", C.validate_project(valid_project(dem_inputs=[])))


class TableContractTests(unittest.TestCase):
    def test_bridge_normalisation_fills_hms_name(self):
        rows = C.normalise_bridges([{"bridge_id": "M2", "x": 1, "y": 2}], default_crs="EPSG:32633")
        self.assertEqual("S_M2", rows[0]["hms_name"])
        self.assertEqual("EPSG:32633", rows[0]["crs"])
        self.assertEqual([], C.validate_bridges(rows))

    def test_duplicate_bridge_id_is_rejected(self):
        rows = C.normalise_bridges([{"bridge_id": "M2", "x": 1, "y": 2},
                                    {"bridge_id": "M2", "x": 3, "y": 4}])
        self.assertTrue(any("重复" in p for p in C.validate_bridges(rows)))

    def test_partial_snap_coordinates_are_rejected(self):
        rows = C.normalise_bridges([{"bridge_id": "M2", "x": 1, "y": 2, "x_snap": 1.5}])
        self.assertTrue(any("x_snap 与 y_snap" in p for p in C.validate_bridges(rows)))

    def test_parameters_pending_source_blocks_hms(self):
        row = {"bridge_id": "M2", "hms_name": "S_M2", "area_hms_input_km2": 8.7, "cn": 74,
               "lag_min": 109, "prf": 484, "parameter_source": "pending", "review_status": "pending"}
        self.assertTrue(any("pending" in p for p in C.validate_parameters([row], require_hms_inputs=True)))
        row["parameter_source"] = "inherited"
        self.assertEqual([], C.validate_parameters([row], require_hms_inputs=True))

    def test_peak_only_statistics_keep_peak_time_empty(self):
        row = {"run_id": "r", "scenario_id": "s", "bridge_id": "M2", "Qpeak_m3s": 70.7,
               "t_peak_min": 300, "V_m3": 1.0, "evidence_status": "peak_only"}
        self.assertTrue(any("t_peak_min 必须为空" in p for p in C.validate_statistics([row])))
        row["t_peak_min"] = ""
        row["V_m3"] = ""
        self.assertEqual([], C.validate_statistics([row]))

    def test_not_run_is_not_zero_flow(self):
        row = {"run_id": "r", "scenario_id": "s", "bridge_id": "M2", "Qpeak_m3s": 0,
               "evidence_status": "not_run"}
        self.assertTrue(any("Qpeak_m3s 必须为空" in p for p in C.validate_statistics([row])))

    def series(self, **overrides):
        row = {"run_id": "r", "scenario_id": "T100_D030", "bridge_id": "M2",
               "datetime": "2000-01-01T00:01:00", "elapsed_min": 1, "Q_m3s": 0.5,
               "units": "M3/S", "data_type": "INST-VAL", "source_file_sha256": "abc",
               "pathname": "//S_M2/FLOW/01Jan2000/1Minute/RUN:R_T100_D030/"}
        row.update(overrides)
        return row

    def loss(self, **overrides):
        return self.series(units="MM", data_type="PER-CUM", Q_m3s=0.1,
                           pathname="//S_M2/PRECIP-LOSS/01Jan2000/1Minute/RUN:R_T100_D030/",
                           **overrides)

    def excess(self, **overrides):
        return self.series(units="MM", data_type="PER-CUM", Q_m3s=0.2,
                           pathname="//S_M2/PRECIP-EXCESS/01Jan2000/1Minute/RUN:R_T100_D030/",
                           **overrides)

    def test_flow_rows_must_carry_flow_units_and_type(self):
        self.assertEqual([], C.validate_series([self.series()]))
        self.assertTrue(any("units 必须是 m3/s" in p
                            for p in C.validate_series([self.series(units="MM")])))
        self.assertTrue(any("data_type 必须是" in p
                            for p in C.validate_series([self.series(data_type="PER-CUM")])))

    def test_hms_loss_and_excess_rows_are_accepted_next_to_the_flow(self):
        self.assertEqual([], C.validate_series([self.series(), self.loss(), self.excess()]))

    def test_loss_and_excess_may_share_the_time_axis_of_the_flow(self):
        rows = [self.series(elapsed_min=1), self.series(elapsed_min=2),
                self.loss(elapsed_min=1), self.excess(elapsed_min=1)]
        self.assertEqual([], C.validate_series(rows))
        # A repeated instant inside one kind is still an error.
        rows.append(self.loss(elapsed_min=1))
        self.assertTrue(any("未严格递增" in p for p in C.validate_series(rows)))

    def test_an_mm_row_with_a_flow_pathname_is_still_rejected(self):
        row = self.series(units="MM", data_type="PER-CUM")
        self.assertTrue(any("units 必须是 m3/s" in p for p in C.validate_series([row])))

    def scenario(self, **overrides):
        row = {"scenario_id": "T100_D030", "T_year": 100, "D_min": 30, "rain_pattern": "uniform",
               "rain_total_mm": 71.05020, "rain_policy": "formula_full_precision",
               "design_factor_applied": 1, "dt_rain_min": 5, "dt_compute_min": 1,
               "start": "2000-01-01T00:00:00", "end": "2000-01-02T12:00:00",
               "basin_name": "Bridge_Basin", "met_name": "Met_T100_D030",
               "control_name": "C_36h_1min", "gage_name": "P_T100_D030",
               "run_name": "R_T100_D030", "evidence_status": "not_run"}
        row.update(overrides)
        return row

    def test_scenario_table_accepts_the_design_factor_flag(self):
        self.assertEqual([], C.validate_scenarios([self.scenario()]))
        self.assertEqual([], C.validate_scenarios([self.scenario(design_factor_applied="")]))
        self.assertTrue(any("design_factor_applied" in p
                            for p in C.validate_scenarios([self.scenario(design_factor_applied=2)])))

    def test_json_writer_refuses_nan(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                C.dump_json(Path(folder) / "x.json", {"value": float("nan")})


class NumericsTests(unittest.TestCase):
    FORMULA = {"a": 5.818, "b_T": 0.177, "b_D": 0.455, "factor": 1.15}

    def test_design_depth_matches_project_formula(self):
        self.assertAlmostEqual(220.084367, N.design_depth_mm(100, 360, self.FORMULA), places=5)
        self.assertAlmostEqual(292.621940, N.design_depth_mm(500, 360, self.FORMULA), places=5)

    def test_uniform_increments_shape_and_total(self):
        increments = N.uniform_increments(220.08, 360, 5, 2160)
        self.assertEqual(432, len(increments))
        self.assertEqual(72, sum(1 for v in increments if v > 0))
        self.assertAlmostEqual(220.08, sum(increments), places=9)
        self.assertEqual(0.0, increments[-1])

    def test_uniform_increments_reject_bad_windows(self):
        with self.assertRaises(ValueError):
            N.uniform_increments(10, 360, 5, 60)
        with self.assertRaises(ValueError):
            N.uniform_increments(10, 7, 5, 60)

    def test_interval_end_times_are_end_of_interval(self):
        stamps = N.interval_end_times("2000-01-01T00:00:00", 5, 2)
        self.assertEqual(["2000-01-01T00:05:00", "2000-01-01T00:10:00"], stamps)

    def test_trapezoid_volume_of_constant_flow(self):
        result = N.peak_and_volume([2.0, 2.0, 2.0], 60, "INST-VAL")
        self.assertAlmostEqual(240.0, result["volume_m3"], places=9)
        self.assertEqual(2.0, result["peak"])

    def test_per_aver_volume_uses_interval(self):
        result = N.peak_and_volume([1.0, 3.0], 60, "PER-AVER")
        self.assertAlmostEqual(240.0, result["volume_m3"], places=9)

    def test_missing_value_is_not_zero(self):
        with self.assertRaises(ValueError):
            N.peak_and_volume([1.0, None, 2.0], 60)

    def test_scs_matches_archived_m2_case(self):
        excess = N.scs_cumulative_excess_mm([160.54920], 74)[0]
        self.assertAlmostEqual(87.79475, excess, places=4)
        self.assertAlmostEqual(17.84865, N.scs_initial_abstraction_mm(74), places=4)
        volume = N.expected_direct_volume_m3(8.699972, excess)
        self.assertAlmostEqual(763811.84, volume, places=0)

    def test_scs_deducts_initial_abstraction_once(self):
        cumulative = [10.0, 20.0, 30.0]
        excess = N.scs_cumulative_excess_mm(cumulative, 74)
        self.assertEqual(0.0, excess[0])
        self.assertGreater(excess[1], 0.0)
        self.assertGreater(excess[2], excess[1])

    def test_relative_deviation_handles_zero(self):
        self.assertIsNone(N.relative_deviation_pct(1.0, 0.0))
        self.assertAlmostEqual(10.0, N.relative_deviation_pct(110.0, 100.0), places=9)


class LayoutTests(unittest.TestCase):
    def test_stage_order_and_downstream(self):
        self.assertEqual("S00_inventory", STAGES[0])
        self.assertEqual("S15_release", STAGES[-1])
        self.assertEqual(16, len(STAGES))
        self.assertEqual(["S04_basins", "S05_characteristics"],
                         downstream_of("S04_basins")[:2])

    def test_stage_file_refuses_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            layout = HydroPaths(folder).run("run1")
            layout.ensure_stage("S01_terrain")
            with self.assertRaises(ValueError):
                layout.stage_file("S01_terrain", "../../secret.txt")

    def test_run_directories_are_isolated(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = HydroPaths(folder)
            first, second = paths.run("a"), paths.run("b")
            self.assertNotEqual(first.stage_dir("S02_drainage"), second.stage_dir("S02_drainage"))


class RecordingStage(Stage):
    def __init__(self, name, depends_on=(), fail=False, review=False, stop_on_review=False,
                 outputs=("result.json",)):
        self.name = name
        self.depends_on = depends_on
        self.stop_on_review = stop_on_review
        self.outputs = outputs
        self._fail = fail
        self._review = review
        self.calls = 0

    def plan(self, ctx):
        return {"stage": self.name}

    def run(self, ctx):
        self.calls += 1
        if self._fail:
            raise RuntimeError("boom")
        ctx.write_json("result.json", {"stage": self.name, "calls": self.calls})

    def verify(self, ctx):
        if self._review:
            return [C.Check("needs_human", "needs_review", "请核定")]
        return [C.Check("ok", "pass", "")]


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.paths = HydroPaths(self.folder.name)
        self.paths.ensure()
        self.store = HydroStore(self.paths.database)
        self.env = Environment(qgis_process=Tool("qgis_process", "x", "4.2.3"),
                               python_qgis=Tool("python-qgis", "x", "3.12"),
                               hms_cmd=Tool("HEC-HMS.cmd", "x", "4.14"),
                               hms_jython=Tool("jython", "x", "2.7.2"),
                               latexmk=Tool("latexmk", "x", "1"),
                               xelatex=Tool("xelatex", "x", "1"),
                               grass_algorithms=["grass:r.watershed", "grass:r.water.outlet"])
        self.store.save_project("demo", "演示", valid_project())
        self.addCleanup(self.folder.cleanup)

    def pipeline(self, stages):
        return Pipeline(self.paths, self.env, self.store, stages)

    def test_runs_in_order_and_writes_manifests(self):
        first = RecordingStage("S00_inventory")
        second = RecordingStage("S01_terrain", depends_on=("S00_inventory",))
        pipeline = self.pipeline([second, first])
        result = pipeline.start("demo", background=False)
        self.assertEqual("complete", result["status"])
        self.assertEqual(1, first.calls)
        self.assertEqual(1, second.calls)
        manifest = pipeline.manifest(result["run_id"], "S01_terrain")
        self.assertEqual("pass", manifest["checks"][0]["status"])
        self.assertTrue(manifest["cache_key"])
        self.assertEqual("result.json", manifest["outputs"][0]["path"])

    def test_missing_dependency_stops_with_needs_data(self):
        second = RecordingStage("S01_terrain", depends_on=("S00_inventory",))
        result = self.pipeline([second]).start("demo", background=False)
        self.assertEqual("needs_data", result["status"])
        self.assertEqual(0, second.calls)

    def test_failure_stops_downstream(self):
        first = RecordingStage("S00_inventory", fail=True)
        second = RecordingStage("S01_terrain", depends_on=("S00_inventory",))
        result = self.pipeline([first, second]).start("demo", background=False)
        self.assertEqual("failed", result["status"])
        self.assertEqual(0, second.calls)
        status = self.pipeline([first, second]).status(result["run_id"])
        self.assertEqual("failed", status["stages"][0]["status"])

    def test_resume_reuses_unchanged_stage(self):
        first = RecordingStage("S00_inventory")
        second = RecordingStage("S01_terrain", depends_on=("S00_inventory",))
        pipeline = self.pipeline([first, second])
        run_id = pipeline.start("demo", background=False)["run_id"]
        self.assertEqual(1, first.calls)
        pipeline.rerun(run_id, "S01_terrain", background=False)
        self.assertEqual(1, first.calls)
        self.assertEqual(2, second.calls)

    def test_review_gate_blocks_until_acknowledged(self):
        first = RecordingStage("S00_inventory")
        gate = RecordingStage("S01_terrain", depends_on=("S00_inventory",), review=True,
                              stop_on_review=True)
        third = RecordingStage("S02_drainage", depends_on=("S01_terrain",))
        pipeline = self.pipeline([first, gate, third])
        run_id = pipeline.start("demo", background=False)["run_id"]
        self.assertEqual("needs_review", pipeline.store.run(run_id)["status"])
        self.assertEqual(0, third.calls)
        pipeline.acknowledge(run_id, "S01_terrain", note="已核对")
        pipeline.resume(run_id, background=False)
        self.assertEqual("complete", pipeline.store.run(run_id)["status"])
        self.assertEqual(1, third.calls)

    def test_review_without_stop_continues_but_marks_run(self):
        first = RecordingStage("S00_inventory", review=True)
        second = RecordingStage("S01_terrain", depends_on=("S00_inventory",))
        result = self.pipeline([first, second]).start("demo", background=False)
        self.assertEqual("needs_review", result["status"])
        self.assertEqual(1, second.calls)

    def test_environment_gate_reports_missing_tools(self):
        env = Environment()
        stage = RecordingStage("S09_hms_run")
        pipeline = Pipeline(self.paths, env, self.store, [stage])
        result = pipeline.start("demo", background=False)
        self.assertEqual("failed", result["status"])
        self.assertEqual(0, stage.calls)

    def test_run_without_stages_is_blocked_not_complete(self):
        result = self.pipeline([]).start("demo", background=False)
        self.assertEqual("blocked", result["status"])
        run = self.pipeline([]).store.run(result["run_id"])
        self.assertIn("尚未注册", run["message"])

    def test_stop_after_reports_the_partial_run(self):
        first = RecordingStage("S00_inventory")
        second = RecordingStage("S01_terrain", depends_on=("S00_inventory",))
        result = self.pipeline([first, second]).start("demo", stop_after="S00_inventory",
                                                     background=False)
        self.assertEqual("complete", result["status"])
        self.assertEqual(0, second.calls)
        run = self.pipeline([first, second]).store.run(result["run_id"])
        self.assertIn("S00_inventory", run["message"])
        self.assertIn("未执行", run["message"])

    def test_rerun_rejects_a_stage_that_is_not_implemented(self):
        first = RecordingStage("S00_inventory")
        pipeline = self.pipeline([first])
        run_id = pipeline.start("demo", background=False)["run_id"]
        with self.assertRaises(ValueError):
            pipeline.rerun(run_id, "S05_characteristics", background=False)

    def test_cancel_stops_before_the_next_stage_and_can_be_resumed(self):
        first = SlowStage("S00_inventory")
        second = RecordingStage("S01_terrain", depends_on=("S00_inventory",))
        pipeline = self.pipeline([first, second])
        run_id = pipeline.start("demo", background=True)["run_id"]
        self._wait_until(lambda: pipeline._active == run_id and first.calls == 1)
        pipeline.cancel(run_id)
        self._wait_until(lambda: not pipeline._lock.locked())
        self.assertEqual("interrupted", self.store.run(run_id)["status"])
        self.assertEqual(1, first.calls)
        self.assertEqual(0, second.calls)
        # An interrupted run is never reported as finished, and it continues.
        pipeline.resume(run_id, background=False)
        self.assertEqual("complete", self.store.run(run_id)["status"])
        self.assertEqual(1, second.calls)

    def test_cancel_refuses_a_run_that_is_not_executing(self):
        pipeline = self.pipeline([RecordingStage("S00_inventory")])
        run_id = pipeline.start("demo", background=False)["run_id"]
        with self.assertRaises(ValueError):
            pipeline.cancel(run_id)

    @staticmethod
    def _wait_until(predicate, timeout=10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return
            time.sleep(0.02)
        raise AssertionError("等待的条件在限定时间内没有成立")


class SlowStage(Stage):
    """Keeps the pipeline busy long enough for a stop request to arrive."""

    def __init__(self, name, seconds=0.4):
        self.name = name
        self.depends_on = ()
        self.stop_on_review = False
        self.outputs = ("result.json",)
        self.seconds = seconds
        self.calls = 0

    def plan(self, ctx):
        return {"stage": self.name}

    def run(self, ctx):
        self.calls += 1
        time.sleep(self.seconds)
        ctx.write_json("result.json", {"stage": self.name})

    def verify(self, ctx):
        return [C.Check("ok", "pass", "")]


class ProcessRegistryTests(unittest.TestCase):
    def test_run_managed_captures_output(self):
        result = run_managed([sys.executable, "-c", "print('hello')"],
                             capture_output=True, text=True)
        self.assertEqual(0, result.returncode)
        self.assertIn("hello", result.stdout)

    def test_terminate_all_stops_a_registered_process(self):
        threading.Thread(target=lambda: (time.sleep(0.4), terminate_all()), daemon=True).start()
        with self.assertRaises(Stopped):
            run_managed([sys.executable, "-c", "import time; time.sleep(60)"],
                        capture_output=True, text=True)


class ImplementationDigestTests(unittest.TestCase):
    """A result may only be reused while the code that produced it is unchanged."""

    def test_digest_covers_the_implementing_package(self):
        self.assertRegex(_implementation_digest(RecordingStage("S00_inventory")),
                         r"^[0-9a-f]{64}$")

    def test_digest_of_a_stage_without_a_source_file_is_empty(self):
        stage = RecordingStage("S00_inventory")
        stage.__class__.__module__ = "nowhere"
        self.assertEqual("", _implementation_digest(stage))

    def test_editing_the_implementation_changes_the_digest(self):
        import importlib

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "hydro_impl_probe.py"
            source.write_text("VALUE = 1\n", encoding="utf-8")
            sys.path.insert(0, str(root))
            try:
                importlib.import_module("hydro_impl_probe")
                stage = RecordingStage("S00_inventory")
                stage.__class__.__module__ = "hydro_impl_probe"
                before = _implementation_digest(stage)
                source.write_text("VALUE = 2\n", encoding="utf-8")
                self.assertNotEqual(before, _implementation_digest(stage))
            finally:
                sys.path.remove(str(root))
                sys.modules.pop("hydro_impl_probe", None)


class EnvironmentProbeTests(unittest.TestCase):
    def test_probe_reports_tools_without_raising(self):
        env = probe()
        self.assertIsInstance(env.problems, list)
        self.assertIsInstance(env.as_dict(), dict)
        if env.qgis_process.ok:
            self.assertTrue(env.python_qgis.ok)
            self.assertIn("grass:r.watershed", env.grass_algorithms)


if __name__ == "__main__":
    unittest.main()
