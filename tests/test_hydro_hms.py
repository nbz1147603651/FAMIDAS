"""Tests for the HEC-HMS side of the hydrology module (stages S06 - S10).

The tests that only touch the pure python helpers (DSS pathname rules, the
component file writers, the stage helpers) always run.  The tests that start
HEC-HMS are guarded by ``FAMIDAS_HMS_TESTS=1`` because they need the program
and several minutes of wall clock time.
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from backend.famidas.hydro.hms import dss
from backend.famidas.hydro.hms import launcher
from backend.famidas.hydro.hms import project_writer as pw
from backend.famidas.hydro.contracts import ContractError, read_csv_rows
from backend.famidas.hydro.envprobe import Environment, find_hms_home
from backend.famidas.hydro.hms import stages as hms_stages
from backend.famidas.hydro.layout import RunLayout
from backend.famidas.hydro.stage import StageContext

HMS_HOME = find_hms_home()
RUN_HMS = os.getenv("FAMIDAS_HMS_TESTS") == "1" and HMS_HOME is not None


def subbasins():
    """The subbasins of the minimal project: the loss is the curve number method."""
    return [{"name": "S_M2", "area_km2": 8.7, "curve_number": 74,
             "initial_abstraction": 17.8486, "lag_min": 109, "impervious_pct": 0},
            {"name": "S_M5", "area_km2": 3.2, "curve_number": 74,
             "initial_abstraction": 17.8486, "lag_min": 60, "impervious_pct": 0}]


# --------------------------------------------------------------------- dss rules


class PathnameTests(unittest.TestCase):
    def test_six_parts_are_read(self):
        parts = dss.parse_pathname("/FAMIDAS/S_M2/FLOW/01Jan2000/1Minute/RUN:R_T100/")
        self.assertEqual("FAMIDAS", parts["A"])
        self.assertEqual("S_M2", parts["B"])
        self.assertEqual("FLOW", parts["C"])
        self.assertEqual("01Jan2000", parts["D"])
        self.assertEqual("1Minute", parts["E"])
        self.assertEqual("RUN:R_T100", parts["F"])

    def test_trailing_slash_does_not_add_a_seventh_part(self):
        with_slash = dss.parse_pathname("//S_M2/FLOW/01Jan2000/1Minute/RUN:R_T100/")
        without = dss.parse_pathname("//S_M2/FLOW/01Jan2000/1Minute/RUN:R_T100")
        self.assertEqual(without, with_slash)
        self.assertEqual(6, len(with_slash))

    def test_too_many_parts_is_rejected(self):
        with self.assertRaises(ContractError):
            dss.parse_pathname("/a/b/c/d/e/f/g/")

    def test_pathname_must_start_with_a_slash(self):
        with self.assertRaises(ContractError):
            dss.parse_pathname("S_M2/FLOW/01Jan2000/1Minute/RUN:R/")

    def test_missing_parts_become_empty(self):
        parts = dss.parse_pathname("/A/B/C")
        self.assertEqual("", parts["D"])
        self.assertEqual("", parts["F"])


class IntervalTests(unittest.TestCase):
    def test_minute_spellings_are_normalised(self):
        for text in ("5MIN", "5min", "5Minute", "5 MIN"):
            self.assertEqual("5Minute", dss.normalise_interval(text))

    def test_a_bare_number_is_a_minute_interval(self):
        self.assertEqual("1Minute", dss.normalise_interval("1"))

    def test_other_units_are_kept(self):
        self.assertEqual("1Hour", dss.normalise_interval("1HOUR"))
        self.assertEqual("15Minute", dss.normalise_interval("15MINUTE"))

    def test_unknown_unit_is_rejected(self):
        with self.assertRaises(ContractError):
            dss.normalise_interval("5FORTNIGHT")


class RecordSelectionTests(unittest.TestCase):
    catalogue = [
        "/FAMIDAS/S_M2/FLOW/01Jan2000/1Minute/RUN:R_T100/",
        "/FAMIDAS/S_M2/FLOW/02Jan2000/1Minute/RUN:R_T100/",
        "/FAMIDAS/S_M5/FLOW/01Jan2000/1Minute/RUN:R_T100/",
        "/FAMIDAS/S_M2/FLOW/01Jan2000/1Minute/RUN:OTHER/",
    ]

    def test_blocks_of_one_logical_dataset_are_kept_together(self):
        found = dss.select_records(self.catalogue, a="FAMIDAS", b="S_M2", c="FLOW",
                                   e="1Minute", f="RUN:R_T100")
        self.assertEqual(2, len(found))

    def test_no_match_is_an_error(self):
        with self.assertRaises(ContractError):
            dss.select_records(self.catalogue, a="FAMIDAS", b="S_M9", c="FLOW",
                               e="1Minute", f="RUN:R_T100")

    def test_an_ambiguous_interval_is_an_error(self):
        catalogue = self.catalogue + [
            "/FAMIDAS/S_M2/FLOW/01Jan2000/5Minute/RUN:R_T100/"]
        with self.assertRaises(ContractError):
            dss.select_records(catalogue, a="FAMIDAS", b="S_M2", c="FLOW",
                               e="", f="RUN:R_T100")

    def test_the_block_date_is_not_part_of_the_identity(self):
        self.assertEqual(dss.logical_key("/A/B/C/01Jan2000/1Minute/RUN:R/"),
                         dss.logical_key("/A/B/C/02Jan2000/1Minute/RUN:R/"))


class PathnameBuilderTests(unittest.TestCase):
    def test_flow_output_pathname_matches_the_hms_convention(self):
        pathname = dss.flow_output_pathname("s_m2", "R_T100_D360", interval=1)
        self.assertEqual("//S_M2/FLOW//1Minute/RUN:R_T100_D360/", pathname)

    def test_precipitation_input_pathname_uses_precip_inc(self):
        pathname = dss.precipitation_input_pathname("P_T100_D360", interval=5,
                                                     block="01Jan2000")
        self.assertEqual("/FAMIDAS/P_T100_D360/PRECIP-INC/01Jan2000/5Minute/OBS/",
                         pathname)


# --------------------------------------------------------------- component files


class BasinFileTests(unittest.TestCase):
    def test_the_parameters_survive_a_round_trip(self):
        parsed = pw.parse_basin(pw.basin_file("Bridge_Basin", subbasins()))
        self.assertEqual("Bridge_Basin", parsed["basin_name"])
        self.assertEqual({"S_M2", "S_M5"}, set(parsed["subbasins"]))
        first = parsed["subbasins"]["S_M2"]
        self.assertAlmostEqual(8.7, float(first["area_km2"]), places=6)
        self.assertEqual(109, int(first["lag_min"]))
        self.assertEqual("SCS", first["transform"])
        self.assertEqual("J_M2", first["downstream"])
        self.assertEqual(2, len(parsed["junctions"]))

    def test_the_loss_method_is_the_one_hms_4_14_accepts(self):
        # HEC-HMS 4.14 writes the curve number method as "LossRate: SCS"; its
        # own run log calls it "SCS Curve Number loss method"
        parsed = pw.parse_basin(pw.basin_file("Bridge_Basin", subbasins()))
        first = parsed["subbasins"]["S_M2"]
        self.assertEqual("SCS", first["loss_method"])
        self.assertAlmostEqual(74.0, float(first["curve_number"]), places=4)
        self.assertAlmostEqual(17.8486, float(first["initial_abstraction"]),
                               places=4)

    def test_a_missing_loss_parameter_is_refused(self):
        subs = [{"name": "S_M2", "area_km2": 8.7, "lag_min": 109,
                 "impervious_pct": 0}]
        with self.assertRaises(ContractError):
            pw.basin_file("Bridge_Basin", subs)

    def test_a_missing_value_stays_blank(self):
        subs = [{"name": "S_M2", "area_km2": None, "curve_number": 74,
                 "initial_abstraction": 17.8486, "lag_min": None,
                 "impervious_pct": 0}]
        parsed = pw.parse_basin(pw.basin_file("Bridge_Basin", subs))
        self.assertEqual("", parsed["subbasins"]["S_M2"]["area_km2"])
        self.assertEqual("", parsed["subbasins"]["S_M2"]["lag_min"])


class MetFileTests(unittest.TestCase):
    def test_every_element_gets_its_own_gage_block(self):
        text = pw.met_file("Met_T100_D360", "Bridge_Basin", "P_T100_D360",
                           subbasins=["S_M2", "S_M5"])
        parsed = pw.parse_met(text)
        self.assertEqual("Weighted Gages", parsed["precip_method"])
        self.assertEqual("Bridge_Basin", parsed["basin_model"])
        self.assertEqual({"S_M2": "P_T100_D360", "S_M5": "P_T100_D360"},
                         parsed["gages"])

    def test_a_met_file_without_elements_has_no_gage_blocks(self):
        parsed = pw.parse_met(pw.met_file("Met_T100_D360", "Bridge_Basin",
                                           "P_T100_D360"))
        self.assertEqual({}, parsed["gages"])


class GageFileTests(unittest.TestCase):
    def test_the_last_modified_pair_is_written(self):
        # without it HEC-HMS 4.14 fails while opening the project with
        # "java.time.DateTimeException: Invalid value for EpochDay"
        text = pw.gage_file("famidas", [{
            "name": "P_T100_D360", "dss_path": "D:/tmp/rain.dss",
            "pathname": "/FAMIDAS/P_T100_D360/PRECIP-INC//5Minute/OBS/",
            "start": datetime(2000, 1, 1), "end": datetime(2000, 1, 2)}])
        self.assertIn("Last Modified Date:", text)
        self.assertIn("Last Modified Time:", text)
        self.assertIn("Data Source Type: External DSS", text)

    def test_the_description_can_be_overridden(self):
        gages = [{"name": "P_T100_D360", "dss_path": "D:/tmp/rain.dss",
                  "pathname": "/FAMIDAS/P_T100_D360/PRECIP-INC//5Minute/OBS/",
                  "start": datetime(2000, 1, 1), "end": datetime(2000, 1, 2)}]
        default = pw.gage_file("famidas", gages)
        named = pw.gage_file("famidas", gages, description="FAMIDAS T100_D360")
        self.assertIn("Description: FAMIDAS design rainfall", default)
        self.assertIn("Description: FAMIDAS T100_D360", named)

    def test_the_gages_are_read_back(self):
        gages = [{"name": "P_T100_D360", "dss_path": "D:/tmp/rain.dss",
                  "pathname": "/FAMIDAS/P_T100_D360/PRECIP-INC//5Minute/OBS/",
                  "start": datetime(2000, 1, 1), "end": datetime(2000, 1, 2)}]
        parsed = pw.parse_gages(pw.gage_file("famidas", gages))
        self.assertEqual("External DSS", parsed["P_T100_D360"]["data_source"])
        self.assertEqual("D:/tmp/rain.dss", parsed["P_T100_D360"]["filename"])


class ControlRunProjectTests(unittest.TestCase):
    def test_the_control_window_survives_a_round_trip(self):
        parsed = pw.parse_control(pw.control_file(
            "C_36h_1min", datetime(2000, 1, 1), datetime(2000, 1, 2, 12), 1))
        self.assertEqual("C_36h_1min", parsed["name"])
        self.assertEqual("1", parsed["interval"])
        self.assertEqual("00:00", parsed["start_time"])

    def test_the_run_survives_a_round_trip(self):
        parsed = pw.parse_runs(pw.run_file(
            "R_T100_D360", "Bridge_Basin", "Met_T100_D360", "C_36h_1min",
            log_file="R_T100_D360.log", dss_file="R_T100_D360.dss"))
        self.assertIn("R_T100_D360", parsed)
        self.assertEqual("Bridge_Basin", parsed["R_T100_D360"]["basin"])
        self.assertEqual("C_36h_1min", parsed["R_T100_D360"]["control"])

    def test_the_project_index_survives_a_round_trip(self):
        parsed = pw.parse_project(pw.hms_project_file(
            "famidas", description="FAMIDAS", basin_name="Bridge_Basin",
            basin_file="famidas.basin", met_name="Met_T100_D360",
            met_file="famidas.met", control_name="C_36h_1min",
            control_file="famidas.control", dss_file="famidas.dss"))
        self.assertEqual([("Bridge_Basin", "famidas.basin")], parsed["basins"])
        self.assertEqual([("Met_T100_D360", "famidas.met")], parsed["mets"])
        self.assertEqual([("C_36h_1min", "famidas.control")], parsed["controls"])
        self.assertEqual("famidas.dss", parsed["dss_file"])


class ElementNameTests(unittest.TestCase):
    def test_a_bridge_id_becomes_an_ascii_element_name(self):
        self.assertEqual("S_M2", pw.element_name("M2"))
        self.assertEqual("S_2M", pw.element_name("2M"))
        self.assertEqual("S_A_B", pw.element_name("A-B"))

    def test_an_empty_bridge_id_is_refused(self):
        with self.assertRaises(ContractError):
            pw.element_name("  ")


# ---------------------------------------------------------------- stage helpers


class ScenarioNameTests(unittest.TestCase):
    def test_the_control_name_is_an_ascii_name(self):
        names = hms_stages._scenario_names(100, 180, 2160, 1)
        self.assertEqual("C_36h_1min", names["control_name"])
        self.assertNotIn(".", names["control_name"])

    def test_a_window_that_is_not_a_whole_hour_uses_minutes(self):
        names = hms_stages._scenario_names(100, 90, 90, 5)
        self.assertEqual("C_90min_5min", names["control_name"])

    def test_the_scenario_id_follows_the_convention(self):
        names = hms_stages._scenario_names(100, 360, 2160, 1)
        self.assertEqual("T100_D360", names["scenario_id"])
        self.assertEqual("P_T100_D360", names["gage_name"])
        self.assertEqual("Met_T100_D360", names["met_name"])
        self.assertEqual("R_T100_D360", names["run_name"])


class RainfallMatrixTests(unittest.TestCase):
    def test_the_formula_is_applied_once(self):
        rainfall = {"mode": "formula",
                    "formula": {"a": 5.818, "b_T": 0.177, "b_D": 0.455, "factor": 1.15},
                    "return_periods": [100], "durations_min": [180]}
        period, duration, total, base, factor, full = \
            hms_stages._rainfall_matrix(rainfall)[0]
        self.assertEqual(100, period)
        self.assertEqual(180, duration)
        self.assertAlmostEqual(base * factor, full, places=9)
        self.assertAlmostEqual(full, total, places=9)
        self.assertAlmostEqual(1.15, factor, places=9)

    def test_explicit_depths_have_no_formula_columns(self):
        rainfall = {"mode": "explicit",
                    "depths": [{"T_year": 50, "D_min": 60, "rain_total_mm": 42.5}]}
        period, duration, total, base, factor, full = \
            hms_stages._rainfall_matrix(rainfall)[0]
        self.assertEqual((50, 60, 42.5), (period, duration, total))
        self.assertIsNone(base)
        self.assertIsNone(factor)
        self.assertIsNone(full)


class SourceRankingTests(unittest.TestCase):
    def test_the_most_cautious_source_wins(self):
        # the row takes the least trustworthy of its sources: pending is the
        # weakest, a derived (uncalibrated) value is weaker than a user value
        self.assertEqual("pending",
                         hms_stages._worst_source(["user_input", "pending"]))
        self.assertEqual("derived_uncalibrated",
                         hms_stages._worst_source(["user_input", "derived_uncalibrated"]))
        self.assertEqual("user_input",
                         hms_stages._worst_source(["gis_derived", "user_input"]))


# ----------------------------------------------------------------- templates

TEMPLATE_DIR = Path(pw.__file__).resolve().parent / "templates"


class TemplateTests(unittest.TestCase):
    """The generated files keep the syntax of the HEC-HMS 4.14 templates."""

    def _template(self, name):
        return (TEMPLATE_DIR / name).read_text(encoding="utf-8")

    def test_every_template_is_shipped(self):
        for name in ("project_hms414.tpl", "basin_hms414.tpl", "met_hms414.tpl",
                     "gage_hms414.tpl", "control_hms414.tpl", "run_hms414.tpl",
                     "README.md"):
            self.assertTrue((TEMPLATE_DIR / name).is_file(), name)

    def test_the_basin_writer_keeps_the_template_keys(self):
        template = self._template("basin_hms414.tpl")
        text = pw.basin_file("Bridge_Basin", subbasins())
        # the keys that the 4.14 sample and the generated file share
        for key in ("Subbasin:", "Junction:", "Last Modified Date:",
                    "Last Modified Time:", "Area:", "Downstream:",
                    "Discretization: None", "Canopy: None", "Surface: None",
                    "LossRate:", "Transform:", "Baseflow:"):
            self.assertIn(key, template, key)
            self.assertIn(key, text, key)
        # the SCS unit hydrograph keys come from the river_bend sample
        for key in ("Lag:", "Unitgraph Type: STANDARD", "Baseflow: None"):
            self.assertIn(key, text, key)

    def test_the_met_writer_keeps_the_template_keys(self):
        template = self._template("met_hms414.tpl")
        text = pw.met_file("Met_T100_D360", "Bridge_Basin", "P_T100_D360",
                           subbasins=["S_M2"])
        for key in ("Meteorology:", "Precipitation Method: Weighted Gages",
                    "Set Missing Data to Default:", "Use Basin Model:",
                    "Precip Method Parameters: Weighted Gages",
                    "Use HEC1 Weighting Scheme: Yes", "Use Indexing: No",
                    "Allow Depth Override: Yes", "Type: Recording",
                    "Gage:", "Volume Weight:", "Temporal Distribution Weight:"):
            self.assertIn(key, template, key)
            self.assertIn(key, text, key)
        self.assertIn("Gage: P_T100_D360", text)
        self.assertIn("Volume Weight: 1", text)
        self.assertIn("Temporal Distribution Weight: 1", text)

    def test_the_gage_writer_keeps_the_template_keys(self):
        template = self._template("gage_hms414.tpl")
        text = pw.gage_file("famidas", [{
            "name": "P_T100_D360", "dss_path": "D:/tmp/rain.dss",
            "pathname": "/FAMIDAS/P_T100_D360/PRECIP-INC//5Minute/OBS/",
            "start": datetime(2000, 1, 1), "end": datetime(2000, 1, 2)}])
        for key in ("Gage Manager:", "Gage Type: Precipitation",
                    "Data Source Type: External DSS", "Filename:", "Pathname:",
                    "Variant: Variant-1", "Start Time:", "End Time:",
                    "End Variant: Variant-1"):
            self.assertIn(key, template, key)
            self.assertIn(key, text, key)

    def test_the_control_run_and_project_writers_keep_the_template_keys(self):
        control = pw.control_file("C_36h_1min", datetime(2000, 1, 1),
                                   datetime(2000, 1, 2, 12), 1)
        for key in ("Control:", "Start Date:", "Start Time:", "End Date:",
                    "End Time:", "Time Interval:"):
            self.assertIn(key, self._template("control_hms414.tpl"), key)
            self.assertIn(key, control, key)

        run = pw.run_file("R_T100_D360", "Bridge_Basin", "Met_T100_D360",
                          "C_36h_1min", log_file="R.log", dss_file="R.dss")
        for key in ("Run:", "Log File:", "DSS File:", "Basin:", "Precip:",
                    "Control:", "Save State Type: None",
                    "Time-Series Output: Save All"):
            self.assertIn(key, self._template("run_hms414.tpl"), key)
            self.assertIn(key, run, key)

        project = pw.hms_project_file(
            "famidas", description="FAMIDAS", basin_name="Bridge_Basin",
            basin_file="famidas.basin", met_name="Met_T100_D360",
            met_file="famidas.met", control_name="C_36h_1min",
            control_file="famidas.control", dss_file="famidas.dss")
        for key in ("Project:", "Version: 4.14", "DSS File Name:", "Precipitation:",
                    "Basin:", "Control:", "FileName:"):
            self.assertIn(key, self._template("project_hms414.tpl"), key)
            self.assertIn(key, project, key)


# --------------------------------------------------------------------- launcher


class LauncherTests(unittest.TestCase):
    def test_the_jython_build_products_are_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "_common.py"
            source.write_text("# -*- coding: utf-8 -*-\n", encoding="utf-8")
            compiled = Path(folder) / "_common$py.class"
            compiled.write_bytes(b"\x00")
            removed = launcher.clear_jython_cache(folder)
            self.assertEqual(["_common$py.class"], removed)
            self.assertFalse(compiled.exists())

    def test_a_clean_directory_reports_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual([], launcher.clear_jython_cache(folder))

    def test_error_markers_are_found_in_the_console_log(self):
        text = "ERROR 20374 something\nall fine\nException: boom\n"
        hits = launcher.log_has_failure(text)
        self.assertEqual(2, len(hits))


# ------------------------------------------------------------------------- S06


def make_context(root, stage, config):
    layout = RunLayout(str(root), "run_test")
    layout.ensure_run()
    layout.ensure_stage(stage)
    return StageContext(layout=layout, config=config, env=Environment(),
                        project_id="test", stage=stage)


GIS_PARAMETERS = [
    {"bridge_id": "M2", "area_geometry_km2": "9.9", "longest_path_m": "1200",
     "path_status": "ok", "z_up_m": "310", "z_out_m": "250",
     "path_slope_m_m": "0.05", "basin_slope_pct": "1.2", "z_min_m": "248",
     "z_mean_m": "256", "z_max_m": "310", "area_basis": "gis"},
    {"bridge_id": "M5", "area_geometry_km2": "3.4", "longest_path_m": "800",
     "path_status": "ok", "z_up_m": "280", "z_out_m": "260",
     "path_slope_m_m": "0.025", "basin_slope_pct": "0.9", "z_min_m": "258",
     "z_mean_m": "262", "z_max_m": "280", "area_basis": "gis"},
]


class S06ParametersStageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = {
            "bridges": [
                {"bridge_id": "M2", "x": 500000, "y": 4800000, "crs": "EPSG:32633",
                 "active": 1, "review_status": "checked"},
                {"bridge_id": "M5", "x": 500100, "y": 4800100, "crs": "EPSG:32633",
                 "active": 1, "review_status": "pending"},
            ],
            "hydro": {
                "loss": {"cn_mode": "uniform", "cn": 74, "ia": "auto_0.2S",
                         "impervious_pct": 0},
                "transform": {"lag_mode": "table",
                              "lag_table": {"M2": 109, "M5": 60}, "prf": 484},
                "baseflow": {"method": "none"},
                "adopted_area_km2": {"M2": 8.7},
            },
        }
        ctx = make_context(self.root, "S05_characteristics", self.config)
        upstream = ctx.path("gis_parameters.csv")
        upstream.parent.mkdir(parents=True, exist_ok=True)
        with upstream.open("w", encoding="utf-8", newline="") as stream:
            stream.write(",".join(GIS_PARAMETERS[0].keys()) + "\n")
            for row in GIS_PARAMETERS:
                stream.write(",".join(row.values()) + "\n")
        self.ctx = make_context(self.root, "S06_parameters", self.config)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_adopted_area_is_not_overwritten_by_the_gis_geometry(self):
        hms_stages.S06ParametersStage().run(self.ctx)
        rows = {row["bridge_id"]: row
                for row in read_csv_rows(self.ctx.path("parameters.csv"))}
        self.assertAlmostEqual(8.7, float(rows["M2"]["area_hms_input_km2"]), places=6)
        self.assertAlmostEqual(9.9, float(rows["M2"]["area_geometry_km2"]), places=6)
        self.assertEqual("user_adopted", rows["M2"]["area_basis"])
        # the bridge without an adopted area keeps the GIS geometry
        self.assertAlmostEqual(3.4, float(rows["M5"]["area_hms_input_km2"]), places=6)

    def test_every_value_has_a_source(self):
        hms_stages.S06ParametersStage().run(self.ctx)
        sources = json.loads(self.ctx.path("parameter_sources.json")
                              .read_text(encoding="utf-8"))["sources"]
        self.assertEqual({"M2", "M5"}, set(sources))
        for bridge_id, detail in sources.items():
            for field, item in detail.items():
                self.assertIn(item["source"], ("gis_derived", "user_input",
                                                "inherited", "derived_uncalibrated",
                                                "pending"))
                self.assertTrue(item["origin"])

    def test_an_unreviewed_bridge_needs_review(self):
        hms_stages.S06ParametersStage().run(self.ctx)
        rows = {row["bridge_id"]: row
                for row in read_csv_rows(self.ctx.path("parameters.csv"))}
        self.assertEqual("checked", rows["M2"]["review_status"])
        self.assertEqual("pending", rows["M5"]["review_status"])
        checks = hms_stages.S06ParametersStage().verify(self.ctx)
        review = [c for c in checks if c.id == "adopted_parameters_reviewed"][0]
        self.assertEqual("needs_review", review.status)

    def test_the_stage_stops_on_review(self):
        self.assertTrue(hms_stages.S06ParametersStage.stop_on_review)

    def test_the_json_helper_reports_a_missing_artefact(self):
        self.assertIsNone(hms_stages.load_json_safe(self.ctx.path("missing.json")))
        self.ctx.path("broken.json").write_text("{not json", encoding="utf-8")
        self.assertIsNone(hms_stages.load_json_safe(self.ctx.path("broken.json")))


# ------------------------------------------------------- HEC-HMS (opt-in) tests


@unittest.skipUnless(RUN_HMS, "set FAMIDAS_HMS_TESTS=1 to start HEC-HMS")
class HmsEndToEndTests(unittest.TestCase):
    """A minimal project that is really computed by HEC-HMS."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.env = Environment(hms_home=str(HMS_HOME))

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_minimal_project_produces_a_flow_record(self):
        start = datetime(2000, 1, 1)
        window = 6 * 60
        dt_rain = 5
        project = self.work / "T100_D360"
        project.mkdir()
        rain_dss = project / "rain.dss"
        pathname = dss.precipitation_input_pathname("P_T100_D360", interval=dt_rain,
                                                     block="01Jan2000")
        values = [220.08 / (360 // dt_rain)] * (360 // dt_rain) + \
                 [0.0] * (window // dt_rain - 360 // dt_rain)
        times = [int((start - datetime(1899, 12, 31)).total_seconds() // 60)
                 + dt_rain * (i + 1) for i in range(len(values))]
        result = launcher.run_script(
            self.env, launcher.script_path(self.env, "write_rain.py"),
            params={"dss_path": str(rain_dss), "pathname": pathname,
                    "values": values, "times": times, "units": "MM",
                    "type": "PER-CUM",
                    "result_path": str(self.work / "rain_result.json")},
            log_path=str(self.work / "rain.log"))
        self.assertEqual(0, result["exit_code"], result["console"][-2000:])
        report = json.loads((self.work / "rain_result.json").read_text(encoding="utf-8"))
        self.assertTrue(report["ok"], report)

        files = {
            "famidas.hms": pw.hms_project_file(
                "famidas", description="FAMIDAS", basin_name="Bridge_Basin",
                basin_file="famidas.basin", met_name="Met_T100_D360",
                met_file="famidas.met", control_name="C_6h_1min",
                control_file="famidas.control", dss_file="famidas.dss"),
            "famidas.basin": pw.basin_file("Bridge_Basin", subbasins()),
            "famidas.met": pw.met_file("Met_T100_D360", "Bridge_Basin",
                                       "P_T100_D360", subbasins=["S_M2", "S_M5"]),
            "famidas.control": pw.control_file(
                "C_6h_1min", start, start + timedelta(minutes=window), 1),
            "famidas.gage": pw.gage_file("famidas", [{
                "name": "P_T100_D360", "dss_path": str(rain_dss),
                "pathname": "/FAMIDAS/P_T100_D360/PRECIP-INC//5Minute/OBS/",
                "start": start, "end": start + timedelta(minutes=window)}]),
            "famidas.run": pw.run_file(
                "R_T100_D360", "Bridge_Basin", "Met_T100_D360", "C_6h_1min",
                log_file="R_T100_D360.log", dss_file="R_T100_D360.dss"),
        }
        for name, text in files.items():
            (project / name).write_text(text, encoding="utf-8")

        outcome = launcher.run_script(
            self.env, launcher.script_path(self.env, "compute.py"),
            params={"project_path": str(project / "famidas.hms"),
                    "run_name": "R_T100_D360",
                    "result_path": str(self.work / "compute_result.json")},
            log_path=str(self.work / "compute.log"))
        self.assertEqual(0, outcome["exit_code"], outcome["console"][-4000:])
        computed = json.loads((self.work / "compute_result.json")
                              .read_text(encoding="utf-8"))
        self.assertTrue(computed["ok"], computed)

        output_dss = project / "R_T100_D360.dss"
        self.assertTrue(output_dss.is_file())
        catalog = self.work / "catalog.csv"
        launcher.run_script(
            self.env, launcher.script_path(self.env, "catalog.py"),
            params={"dss_path": str(output_dss), "out_csv": str(catalog),
                    "result_path": str(self.work / "catalog.json"),
                    "scenario_id": "T100_D360", "details": True},
            log_path=str(self.work / "catalog.log"))
        rows = read_csv_rows(catalog)
        flow = [row for row in rows
                if dss.parse_pathname(row["pathname"])["C"] == "FLOW"
                and dss.parse_pathname(row["pathname"])["B"] == "S_M2"]
        self.assertTrue(flow, rows)

    def test_a_missing_run_name_reports_the_hms_error(self):
        project = self.work / "T100_D360"
        project.mkdir()
        (project / "famidas.hms").write_text(pw.hms_project_file(
            "famidas", description="FAMIDAS", basin_name="Bridge_Basin",
            basin_file="famidas.basin", met_name="Met_T100_D360",
            met_file="famidas.met", control_name="C_6h_1min",
            control_file="famidas.control", dss_file="famidas.dss"),
            encoding="utf-8")
        outcome = launcher.run_script(
            self.env, launcher.script_path(self.env, "compute.py"),
            params={"project_path": str(project / "famidas.hms"),
                    "run_name": "R_DOES_NOT_EXIST",
                    "result_path": str(self.work / "compute_result.json")},
            log_path=str(self.work / "compute.log"))
        self.assertNotEqual(0, outcome["exit_code"])
        payload = json.loads((self.work / "compute_result.json")
                              .read_text(encoding="utf-8"))
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["error"])
        # the error has to be the one of HEC-HMS, not a NameError of the script
        self.assertNotIn("NameError", payload["error"])
        self.assertNotIn("NameError", outcome["console"])


if __name__ == "__main__":
    unittest.main()
