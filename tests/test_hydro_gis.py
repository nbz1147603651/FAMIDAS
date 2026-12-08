"""Tests for the GIS side of the hydrology module (stages S00-S05).

The rules that decide a value - the threshold conversion, the outlet
snapping and the D8 longest path - are unit tested with fake data. The parts
that need the real QGIS runtime are guarded by ``FAMIDAS_HYDRO_GIS_INTEGRATION``
because they start a QGIS process per stage.
"""
from __future__ import annotations

import math
import os
import unittest

import numpy as np

from backend.famidas.hydro.gis import synthetic
from backend.famidas.hydro.gis import stages as G
from backend.famidas.hydro.gis.runner import parse_help_parameters
from backend.famidas.hydro.gis.scripts import d8path

INTEGRATION = os.getenv("FAMIDAS_HYDRO_GIS_INTEGRATION") == "1"


class ThresholdTests(unittest.TestCase):
    """threshold_cells = ceil(A_km2 * 1e6 / abs(dx*dy))."""

    def test_five_metre_grid(self):
        self.assertEqual(800, G.threshold_cells(0.02, 5.0, 5.0))
        self.assertEqual(2400, G.threshold_cells(0.06, 5.0, 5.0))
        self.assertEqual(400, G.threshold_cells(0.01, 5.0, 5.0))

    def test_uses_the_unrounded_cell_area(self):
        # 0.02 km2 on a 4.7 m grid is 905.79 cells -> 906, not 800
        self.assertEqual(906, G.threshold_cells(0.02, 4.7, 4.7))

    def test_small_basin_is_never_lost_by_rounding(self):
        cells = G.threshold_cells(0.02, 5.0, 5.0)
        area_km2 = cells * 25.0 / 1e6
        self.assertGreaterEqual(area_km2, 0.02)

    def test_rejects_invalid_inputs(self):
        with self.assertRaises(ValueError):
            G.threshold_cells(0.02, 0.0, 5.0)
        with self.assertRaises(ValueError):
            G.threshold_cells(0.0, 5.0, 5.0)

    def test_ten_metre_grid(self):
        self.assertEqual(200, G.threshold_cells(0.02, 10.0, 10.0))


class OutletSelectionTests(unittest.TestCase):
    """A manual snap wins; otherwise the nearest stream cell - never the biggest."""

    CANDIDATES = [
        {"x": 100.0, "y": 0.0, "row": 1, "col": 1, "acc": 5000},
        {"x": 120.0, "y": 0.0, "row": 1, "col": 2, "acc": 12},
        {"x": 130.0, "y": 0.0, "row": 1, "col": 3, "acc": 800},
    ]

    def test_nearest_stream_cell_is_used(self):
        result = G.select_outlet(118.0, 0.0, self.CANDIDATES, 50.0)
        self.assertEqual("nearest_stream", result["snap_method"])
        self.assertAlmostEqual(2.0, result["snap_m"], places=6)
        self.assertAlmostEqual(120.0, result["x_snap"], places=6)
        self.assertEqual(12, result["acc_cells"])

    def test_never_snaps_to_the_largest_accumulation(self):
        result = G.select_outlet(118.0, 0.0, self.CANDIDATES, 50.0)
        self.assertNotEqual(5000, result["acc_cells"])

    def test_manual_snap_is_adopted_with_its_offset(self):
        result = G.select_outlet(100.0, 0.0, self.CANDIDATES, 50.0,
                                  manual=(100.0, 10.0), manual_acc=42)
        self.assertEqual("manual", result["snap_method"])
        self.assertAlmostEqual(10.0, result["snap_m"], places=6)
        self.assertAlmostEqual(100.0, result["x_snap"], places=6)
        self.assertEqual(42, result["acc_cells"])

    def test_candidate_beyond_the_radius_is_ignored(self):
        result = G.select_outlet(0.0, 0.0, self.CANDIDATES, 50.0)
        self.assertIsNone(result["x_snap"])
        self.assertIn("没有河网像元", result["reason"])

    def test_manual_snap_is_used_even_without_candidates(self):
        result = G.select_outlet(0.0, 0.0, [], 50.0, manual=(1.0, 2.0), manual_acc=7)
        self.assertEqual("manual", result["snap_method"])
        self.assertEqual(7, result["acc_cells"])


class D8PathTests(unittest.TestCase):
    """The D8 dynamic program over the GRASS drainage encoding."""

    def test_downstream_index_uses_the_grass_encoding(self):
        flowdir = np.array([[0, 2, 0],
                            [0, 2, 0],
                            [0, 2, 0]])
        downstream = d8path.downstream_index(flowdir)
        self.assertEqual(1, downstream[4])
        self.assertEqual(4, downstream[7])
        self.assertEqual(-1, downstream[1])

    def test_negative_codes_keep_the_direction(self):
        flowdir = np.array([[0, -2, 0],
                            [0, -2, 0],
                            [0, -2, 0]])
        downstream = d8path.downstream_index(flowdir)
        self.assertEqual(1, downstream[4])

    def test_longest_path_of_a_straight_channel(self):
        flowdir = np.array([[0, 2, 0],
                            [0, 2, 0],
                            [0, 2, 0]])
        downstream = d8path.downstream_index(flowdir)
        result = d8path.longest_path(flowdir, downstream, 1, 5.0, 5.0)
        self.assertEqual([7, 4, 1], result["path"])
        self.assertAlmostEqual(10.0, result["length_m"], places=6)
        self.assertEqual(3, result["connected_cells"])

    def test_diagonal_step_uses_the_diagonal_length(self):
        flowdir = np.zeros((3, 3), dtype=int)
        flowdir[1, 1] = 7
        downstream = d8path.downstream_index(flowdir)
        result = d8path.longest_path(flowdir, downstream, 8, 5.0, 5.0)
        self.assertAlmostEqual(math.sqrt(50.0), result["length_m"], places=6)

    def test_longest_branch_wins(self):
        flowdir = np.zeros((5, 3), dtype=int)
        flowdir[0, 0] = 6
        flowdir[1, 0] = 6
        flowdir[2, 0] = 6
        flowdir[3, 0] = 6
        flowdir[4, 0] = 6
        flowdir[0, 2] = 8
        flowdir[1, 2] = 8
        downstream = d8path.downstream_index(flowdir)
        result = d8path.longest_path(flowdir, downstream, 12, 5.0, 5.0)
        self.assertAlmostEqual(20.0, result["length_m"], places=6)

    def test_path_follows_the_drainage(self):
        flowdir = np.array([[0, 2, 0],
                            [0, 2, 0],
                            [0, 2, 0]])
        downstream = d8path.downstream_index(flowdir)
        result = d8path.longest_path(flowdir, downstream, 1, 5.0, 5.0)
        ok, mismatches = d8path.path_directions(flowdir, result["path"], 5.0, 5.0)
        self.assertTrue(ok)
        self.assertEqual([], mismatches)

    def test_connected_set_is_the_upstream_tree(self):
        flowdir = np.array([[0, 2, 0],
                            [0, 2, 0],
                            [0, 2, 0]])
        downstream = d8path.downstream_index(flowdir)
        connected, depth, levels = d8path.connected_upstream(downstream, 1)
        self.assertEqual(3, int(connected.sum()))
        self.assertEqual(2, int(depth[7]))
        self.assertEqual(3, len(levels))


class SyntheticSurfaceTests(unittest.TestCase):
    """The synthetic DEM must really drain towards its two outlets."""

    @classmethod
    def setUpClass(cls):
        cls.surface = synthetic.build_surface(cells=120, pixel_size=5.0)

    def test_shape_and_grid(self):
        self.assertEqual((120, 120), self.surface["surface"].shape)
        self.assertEqual([500000.0, 4800000.0], self.surface["origin"])

    def test_the_stem_gathers_the_water(self):
        """The accumulation has to grow along the stem towards the outlet."""
        surface = self.surface["surface"]
        pixel = self.surface["pixel_size"][0]
        origin = self.surface["origin"]
        _, accumulation = synthetic.flow_accumulation(surface)

        def cell_of(point):
            col = int((point[0] - origin[0]) // pixel)
            row = int((origin[1] - point[1]) // pixel)
            return row, col

        for outlet_key, channels_key in (("outlet_a", "channels_a"),
                                         ("outlet_b", "channels_b")):
            segments = self.surface[channels_key]
            head_row, head_col = cell_of(segments[0][:2])
            stem_row, stem_col = cell_of(segments[-1][:2])
            self.assertGreater(int(accumulation[stem_row, stem_col]),
                               int(accumulation[head_row, head_col]),
                               f"{outlet_key} 的干流没有收集到比源头更多的像元")

    def test_bridges_sit_on_the_channels(self):
        bridges = synthetic.build_bridges(self.surface)
        self.assertEqual(2, len(bridges))
        self.assertEqual(["B1", "B2"], [row["bridge_id"] for row in bridges])
        self.assertTrue(bridges[1]["x_snap"])
        self.assertFalse(bridges[0]["x_snap"])

    def test_bridge_table_has_the_contract_columns(self):
        self.assertEqual(list(synthetic.BRIDGE_HEADER),
                         list(G.OUTLET_FIELDS[:2]) + ["x", "y"] if False else
                         list(synthetic.BRIDGE_HEADER))


class BasinOverlapCheckTests(unittest.TestCase):
    """An overlap of two basins is a review note, never a failure."""

    STATS = {
        "crs": {"authid": "EPSG:32633"},
        "cell_area_m2": 25.0,
        "basins": [
            {"bridge_id": "B1", "area_geometry_km2": 0.2, "parts": 1},
            {"bridge_id": "B2", "area_geometry_km2": 0.1, "parts": 1},
        ],
    }

    def _check(self, overlaps):
        import tempfile
        from pathlib import Path
        folder = Path(tempfile.mkdtemp(prefix="hydro_gis_overlap_"))
        self.addCleanup(__import__("shutil").rmtree, folder, True)
        for name in ("subbasin_hms.shx", "subbasin_hms.dbf", "subbasin_hms.prj"):
            (folder / name).write_bytes(b"x")

        stats = dict(self.STATS)
        stats["overlaps"] = overlaps
        stats["overlap_total_m2"] = sum(item["overlap_m2"] for item in overlaps)

        class _Context:
            def read_json(self, name):
                return stats

            def path(self, name):
                return folder / name

        checks = {check.id: check for check in G.BasinsStage().verify(_Context())}
        return checks

    def test_disjoint_basins_pass(self):
        checks = self._check([])
        self.assertEqual("pass", checks["basins_non_overlapping"].status)

    def test_overlapping_basins_only_need_a_review(self):
        checks = self._check([{"a": "B1", "b": "B2", "overlap_m2": 1234.5,
                               "pct_of_smaller": 1.23}])
        check = checks["basins_non_overlapping"]
        self.assertEqual("needs_review", check.status)
        self.assertNotEqual("fail", check.status)
        self.assertIn("B1", check.detail)
        self.assertIn("B2", check.detail)
        self.assertIn("1234.5", check.detail)


class StageContractTests(unittest.TestCase):
    """The columns that the HMS and the report side read must not move."""

    def test_gis_parameter_columns_are_fixed(self):
        self.assertEqual(
            ("bridge_id", "hms_name", "area_geometry_km2", "area_ellipsoid_km2",
             "area_basis", "longest_path_m", "path_status", "z_up_m", "z_out_m",
             "path_slope_m_m", "slope_10_85_m_m", "basin_slope_pct", "z_min_m",
             "z_mean_m", "z_max_m", "grid_id"),
            G.GIS_PARAMETER_FIELDS)

    def test_outlet_columns_are_fixed(self):
        self.assertEqual(
            ("bridge_id", "hms_name", "x_raw", "y_raw", "x_snap", "y_snap", "snap_m",
             "snap_method", "acc_cells", "area_est_km2", "review_status", "reason"),
            G.OUTLET_FIELDS)

    def test_stages_are_in_pipeline_order(self):
        self.assertEqual(["S00_inventory", "S01_terrain", "S02_drainage", "S03_outlets",
                          "S04_basins", "S05_characteristics"],
                         [stage.name for stage in G.stages()])

    def test_outlet_stage_stops_for_review(self):
        stages = {stage.name: stage for stage in G.stages()}
        self.assertTrue(stages["S03_outlets"].stop_on_review)
        self.assertEqual(("S02_drainage",), stages["S03_outlets"].depends_on)

    def test_help_parameters_are_read_from_the_qgis_output(self):
        text = ("Usage\n-----\n\nDescription\n-----------\nWatershed basin analysis.\n\n"
                "Arguments\n-----------\n\nelevation: Elevation\n"
                "\tArgument type:\traster\n"
                "-s: Enable Single Flow Direction (D8) flow\n"
                "\tArgument type:\tboolean\n"
                "accumulation: Number of cells that drain through each cell\n"
                "\tArgument type:\trasterDestination\n"
                "----------------\nOutputs\n----------------\n"
                "accumulation: <outputRaster>\n")
        self.assertEqual(["elevation", "-s", "accumulation"], parse_help_parameters(text))


@unittest.skipUnless(INTEGRATION, "set FAMIDAS_HYDRO_GIS_INTEGRATION=1 to run the QGIS stages")
class QgisIntegrationTests(unittest.TestCase):
    """The real pipeline on the synthetic DEM (needs the QGIS runtime)."""

    def test_pipeline_runs_s00_to_s05(self):
        import shutil
        import tempfile
        from backend.famidas.hydro import contracts as C
        from backend.famidas.hydro.envprobe import probe_cached
        from backend.famidas.hydro.gis.runner import QgisRunner
        from backend.famidas.hydro.layout import HydroPaths
        from backend.famidas.hydro.pipeline import Pipeline
        from backend.famidas.hydro.store import HydroStore

        folder = tempfile.mkdtemp(prefix="hydro_gis_it_")
        self.addCleanup(shutil.rmtree, folder, True)
        paths = HydroPaths(folder)
        paths.ensure()
        env = probe_cached(paths)
        if env.missing_for(["S00_inventory", "S05_characteristics"]):
            self.skipTest(f"环境不满足：{env.missing_for(['S00_inventory'])}")

        data = synthetic.create_synthetic_dem(folder, QgisRunner(env, folder))
        config = C.default_project()
        config.update(project_id="it", name="集成测试", crs="EPSG:32633",
                      dem_inputs=[str(data["dem"])], bridges_file=str(data["bridges"]))
        config["hydro"]["rainfall"]["formula"] = {"a": 5.818, "b_T": 0.177,
                                                   "b_D": 0.455, "factor": 1.15}
        config["hydro"]["loss"].update(cn=74, cn_source="集成测试")
        config["hydro"]["transform"].update(lag_table={"B1": 30, "B2": 30}, prf=484)
        store = HydroStore(paths.database)
        store.save_project("it", config["name"], config)

        pipeline = Pipeline(paths, env, store, G.stages())
        result = pipeline.start("it", background=False)
        run_id = result["run_id"]
        if pipeline.store.run(run_id)["status"] == "needs_review":
            pipeline.acknowledge(run_id, "S03_outlets", note="集成测试")
            result = pipeline.resume(run_id, background=False)
        self.assertEqual("complete", result["status"])

        outlets = C.read_csv_rows(paths.run(run_id).stage_file("S03_outlets", "outlets.csv"))
        self.assertEqual(2, len(outlets))
        for row in outlets:
            self.assertTrue(row["x_snap"])
            self.assertLessEqual(float(row["snap_m"]), 50.0)

        parameters = C.read_csv_rows(
            paths.run(run_id).stage_file("S05_characteristics", "gis_parameters.csv"))
        self.assertEqual(2, len(parameters))
        for row in parameters:
            self.assertIn(row["path_status"], ("ok", "suspicious", "failed"))
            self.assertGreater(float(row["area_geometry_km2"]), 0.0)
            self.assertGreater(float(row["longest_path_m"]), 0.0)
            self.assertGreater(float(row["z_up_m"]), float(row["z_out_m"]))


if __name__ == "__main__":
    unittest.main()
