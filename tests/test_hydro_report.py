"""Tests of the report side (S11–S15) of the hydrology module.

The synthetic data of these tests follows the contracts: the scenario names
follow ``T{T}_D{D:03d}``, the control is ``C_{duration_h}h_{dt_compute}min``,
the series carries the pipeline run id and the digest of the output DSS.

The expected numbers are written out by hand in the tests, so a test fails
when the production code computes something else — they are not recomputed
with the functions under test.
"""
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta

from backend.famidas.hydro import contracts as C
from backend.famidas.hydro.envprobe import Environment
from backend.famidas.hydro.layout import HydroPaths
from backend.famidas.hydro.report import summarise, validate
from backend.famidas.hydro.report.render import escape_latex, scan_placeholders
from backend.famidas.hydro.report.stages import stages
from backend.famidas.hydro.stage import StageContext

HAS_LATEX = shutil.which("latexmk") is not None

CONTROL_START = "2000-01-01T00:00:00"
WINDOW_MIN = 360
DT_MIN = 5
DT_RAIN_MIN = 5
DSS_SHA = "a" * 64

#: The synthetic bridges: (bridge_id, hms_name, area_hms, area_gis, cn, lag_min).
BRIDGES = (
    ("M2", "S_M2", 2.0, 2.05, 74.0, 30.0),
    ("M5", "S_M5", 1.5, 1.49, 80.0, 45.0),
)

#: The synthetic scenarios: (scenario_id, T, D, total rain in mm, evidence).
SCENARIOS = (
    ("T100_D060", 100, 60, 60.0, "complete"),
    ("T100_D120", 100, 120, 100.0, "complete"),
    ("T100_D180", 100, 180, 130.0, "not_run"),
)


# ------------------------------------------------------------------ the fake data


def scs_excess_mm(cumulative_rain, cn):
    """An independent implementation of the SCS curve number excess.

    Written out again in the test so that the expected numbers do not depend on
    the function under test.
    """
    storage = 25400.0 / cn - 254.0
    abstraction = 0.2 * storage
    out = []
    for rain in cumulative_rain:
        if rain <= abstraction:
            out.append(0.0)
        else:
            out.append((rain - abstraction) ** 2 / (rain - abstraction + storage))
    return out


def rain_increments(total_mm, duration_min, window_min, dt_min):
    """Uniform storm, padded with zeros to the end of the window."""
    wet = duration_min // dt_min
    every = window_min // dt_min
    step = total_mm / wet
    return [step] * wet + [0.0] * (every - wet)


def route_hydrograph(excess_increments, area_km2, lag_min, dt_min=DT_MIN):
    """Route the excess with a linear reservoir.

    The outflow volume of the reservoir equals the inflow volume, so the
    routed hydrograph carries the volume of the net rainfall.
    """
    dt = dt_min * 60.0
    lag = lag_min * 60.0
    storage = 0.0
    out = []
    for excess in excess_increments:
        inflow = excess * area_km2 * 1000.0 / dt
        outflow = (storage + inflow * dt / 2.0) / (lag + dt / 2.0)
        storage += (inflow - outflow) * dt
        out.append(outflow)
    return out


def trapezoid_volume(values, dt_seconds):
    """An independent trapezoidal integration, written out again for the test."""
    total = 0.0
    for index in range(len(values) - 1):
        total += (values[index] + values[index + 1]) / 2.0 * dt_seconds
    return total


def build_synthetic_inputs(layout, run_id):
    """Write the upstream products of S03, S04, S05, S06, S07 and S10."""
    for stage in ("S03_outlets", "S04_basins", "S05_characteristics", "S06_parameters",
                  "S07_rainfall", "S10_dss_extract"):
        layout.ensure_stage(stage)

    # --- S03: outlets ----------------------------------------------------
    with (layout.stage_dir("S03_outlets") / "outlets.csv").open("w", encoding="utf-8",
                                                                 newline="") as stream:
        stream.write("bridge_id,hms_name,x,y,outlet_role,snap_offset_m,reason\n")
        for index, (bridge_id, hms_name, *_rest) in enumerate(BRIDGES):
            stream.write(f"{bridge_id},{hms_name},{500000.0 + index * 500.0},"
                         f"{4800000.0 + index * 400.0},tributary,0.0,synthetic\n")

    # --- S04: basins ------------------------------------------------------
    features = []
    for index, (bridge_id, *_rest) in enumerate(BRIDGES):
        x = 500000.0 + index * 500.0
        y = 4800000.0 + index * 400.0
        ring = [[x, y], [x + 1500.0, y], [x + 1500.0, y + 1200.0], [x, y + 1200.0],
                [x, y]]
        features.append({"type": "Feature",
                         "properties": {"bridge_id": bridge_id, "hms_name": f"S_{bridge_id}"},
                         "geometry": {"type": "Polygon", "coordinates": [ring]}})
    (layout.stage_dir("S04_basins") / "basins.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")

    # --- S05: terrain characteristics ------------------------------------
    with (layout.stage_dir("S05_characteristics") / "gis_parameters.csv").open(
            "w", encoding="utf-8", newline="") as stream:
        stream.write("bridge_id,hms_name,area_geometry_km2,area_ellipsoid_km2,area_basis,"
                     "longest_path_m,path_status,z_up_m,z_out_m,path_slope_m_m,"
                     "slope_10_85_m_m,basin_slope_pct,z_min_m,z_mean_m,z_max_m,grid_id\n")
        for index, (bridge_id, hms_name, _area_hms, area_gis, _cn, _lag) in enumerate(BRIDGES):
            stream.write(f"{bridge_id},{hms_name},{area_gis:.4f},{area_gis * 1.0004:.4f},"
                         f"planar,{1200.0 + index * 100.0:.1f},ok,{180.0 + index * 20.0:.1f},"
                         f"{120.0 + index * 20.0:.1f},0.05,0.06,4.2,"
                         f"{120.0:.1f},{150.0:.1f},{180.0:.1f},GRID_{index}\n")
    lines = []
    for index, (bridge_id, *_rest) in enumerate(BRIDGES):
        x = 500000.0 + index * 500.0
        y = 4800000.0 + index * 400.0
        lines.append({"type": "Feature",
                      "properties": {"bridge_id": bridge_id},
                      "geometry": {"type": "LineString",
                                   "coordinates": [[x, y], [x + 600.0, y + 900.0],
                                                   [x + 1500.0, y + 1200.0]]}})
    (layout.stage_dir("S05_characteristics") / "longest_path.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": lines}), encoding="utf-8")

    # --- S06: adopted parameters -----------------------------------------
    with (layout.stage_dir("S06_parameters") / "parameters.csv").open(
            "w", encoding="utf-8", newline="") as stream:
        stream.write(",".join(C.PARAMETER_FIELDS) + "\n")
        for index, (bridge_id, hms_name, area_hms, area_gis, cn, lag) in enumerate(BRIDGES):
            row = {
                "bridge_id": bridge_id, "hms_name": hms_name,
                "area_geometry_km2": f"{area_gis:.4f}", "area_hms_input_km2": f"{area_hms:.4f}",
                "area_basis": "gis_planar", "longest_path_m": f"{1200.0 + index * 100.0:.1f}",
                "path_status": "ok", "z_up_m": f"{180.0 + index * 20.0:.1f}",
                "z_out_m": f"{120.0 + index * 20.0:.1f}", "path_slope_m_m": "0.05",
                "basin_slope_pct": "4.2", "z_min_m": "120.0", "z_mean_m": "150.0",
                "z_max_m": "180.0", "cn": f"{cn:.0f}", "ia_mm": "", "impervious_pct": "0",
                "lag_min": f"{lag:.0f}", "prf": "484", "baseflow": "none",
                "parameter_source": "inherited", "review_status": "checked",
            }
            stream.write(",".join(str(row.get(key, "")) for key in C.PARAMETER_FIELDS) + "\n")
    sources = {}
    for bridge_id, _hms_name, _area_hms, _area_gis, cn, lag in BRIDGES:
        sources[bridge_id] = {"cn": {"value": cn, "source": "历史基线（合成）"},
                              "lag_min": {"value": lag, "source": "历史基线（合成）"},
                              "prf": {"value": 484, "source": "历史基线（合成）"}}
    (layout.stage_dir("S06_parameters") / "parameter_sources.json").write_text(
        json.dumps({"bridges": sources}, ensure_ascii=False), encoding="utf-8")

    # --- S07: rainfall scenarios -----------------------------------------
    with (layout.stage_dir("S07_rainfall") / "scenarios.csv").open(
            "w", encoding="utf-8", newline="") as stream:
        stream.write(",".join(C.SCENARIO_FIELDS) + "\n")
        for scenario_id, period, duration, total, evidence in SCENARIOS:
            row = {
                "scenario_id": scenario_id, "T_year": period, "D_min": duration,
                "rain_pattern": "uniform", "rain_total_mm": f"{total:.1f}",
                "rain_policy": "formula_full_precision", "dt_rain_min": DT_RAIN_MIN,
                "dt_compute_min": DT_MIN, "start": CONTROL_START,
                "end": (datetime.fromisoformat(CONTROL_START)
                        + timedelta(minutes=WINDOW_MIN)).isoformat(),
                "basin_name": "Bridge_Basin",
                "met_name": f"Met_{scenario_id}",
                "control_name": f"C_{WINDOW_MIN // 60}h_{DT_MIN}min",
                "gage_name": f"P_{scenario_id}", "run_name": f"R_{scenario_id}",
                "evidence_status": evidence,
            }
            stream.write(",".join(str(row.get(key, "")) for key in C.SCENARIO_FIELDS) + "\n")
    summary = {}
    for scenario_id, _period, duration, total, _evidence in SCENARIOS:
        increments = rain_increments(total, duration, WINDOW_MIN, DT_RAIN_MIN)
        with (layout.stage_dir("S07_rainfall") / f"rain_{scenario_id}.csv").open(
                "w", encoding="utf-8", newline="") as stream:
            stream.write("datetime_end,end_min,increment_mm\n")
            start = datetime.fromisoformat(CONTROL_START)
            for index, value in enumerate(increments):
                end = start + timedelta(minutes=DT_RAIN_MIN * (index + 1))
                stream.write(f"{end.isoformat()},{DT_RAIN_MIN * (index + 1)},{value:.10f}\n")
        summary[scenario_id] = {"total_mm": total, "intervals": len(increments),
                                "dt_rain_min": DT_RAIN_MIN, "duration_min": duration}
    (layout.stage_dir("S07_rainfall") / "rain_summary.json").write_text(
        json.dumps({"scenarios": summary}, ensure_ascii=False), encoding="utf-8")

    # --- S10: the extracted series ---------------------------------------
    series_rows = []
    catalog = []
    for scenario_id, _period, duration, total, evidence in SCENARIOS:
        if evidence == "not_run":
            continue
        increments = rain_increments(total, duration, WINDOW_MIN, DT_RAIN_MIN)
        cumulative, running = [], 0.0
        for value in increments:
            running += value
            cumulative.append(running)
        for bridge_id, _hms_name, area_hms, _area_gis, cn, lag in BRIDGES:
            excess = scs_excess_mm(cumulative, cn)
            increments_excess = [excess[0]] + [excess[i] - excess[i - 1]
                                               for i in range(1, len(excess))]
            flows = route_hydrograph(increments_excess, area_hms, lag)
            start = datetime.fromisoformat(CONTROL_START)
            limit = len(flows)
            note = ""
            if (bridge_id, scenario_id) == ("M2", "T100_D120"):
                limit = len(flows)          # a missing measurement in the middle
                note = "missing"
            if (bridge_id, scenario_id) == ("M5", "T100_D120"):
                limit = 180 // DT_MIN       # the series stops before the window ends
                note = "truncated"
            for index in range(limit):
                elapsed = DT_MIN * (index + 1)
                value = flows[index]
                if note == "missing" and elapsed == 45:
                    value = None
                series_rows.append({
                    "run_id": run_id, "scenario_id": scenario_id, "bridge_id": bridge_id,
                    "datetime": (start + timedelta(minutes=elapsed)).isoformat(),
                    "elapsed_min": elapsed,
                    "Q_m3s": "" if value is None else f"{value:.10f}",
                    "units": "M3/S", "data_type": "INST-VAL",
                    "source_file_sha256": DSS_SHA,
                    "pathname": f"/FAMIDAS/HYDRO/{scenario_id}/FLOW/{bridge_id}",
                })
            catalog.append({
                "pathname": f"/FAMIDAS/HYDRO/{scenario_id}/FLOW/{bridge_id}",
                "record_type": "INST-VAL", "units": "M3/S", "start": CONTROL_START,
                "end": (datetime.fromisoformat(CONTROL_START)
                        + timedelta(minutes=WINDOW_MIN)).isoformat(),
                "interval_min": DT_MIN, "n_values": limit,
                "source_file_sha256": DSS_SHA,
            })
    with (layout.stage_dir("S10_dss_extract") / "series.csv").open(
            "w", encoding="utf-8", newline="") as stream:
        stream.write(",".join(C.SERIES_FIELDS) + "\n")
        for row in series_rows:
            stream.write(",".join(str(row.get(key, "")) for key in C.SERIES_FIELDS) + "\n")
    with (layout.stage_dir("S10_dss_extract") / "dss_catalog.csv").open(
            "w", encoding="utf-8", newline="") as stream:
        stream.write("pathname,record_type,units,start,end,interval_min,n_values,"
                     "source_file_sha256\n")
        for row in catalog:
            stream.write(",".join(str(row[key]) for key in
                                  ("pathname", "record_type", "units", "start", "end",
                                   "interval_min", "n_values", "source_file_sha256")) + "\n")
    (layout.stage_dir("S10_dss_extract") / "series_metadata.json").write_text(
        json.dumps({"run_id": run_id, "records": len(catalog),
                    "rows": len(series_rows),
                    "source_file_sha256": DSS_SHA}, ensure_ascii=False), encoding="utf-8")
    return {"rows": len(series_rows), "records": len(catalog)}


_RUN_CACHE: dict[str, dict] = {}


def run_report_stages(layout, run_id, config=None):
    """Run S11–S15 on a layout and return the stage results.

    The result is cached per run directory: the whole chain, including the
    LaTeX compilation, is expensive and every test of a class looks at the
    same products.
    """
    key = str(layout.run_dir)
    if key in _RUN_CACHE:
        return _RUN_CACHE[key]
    settings = config or {
        "project_id": "smoke", "name": "合成冒烟项目", "crs": "EPSG:32633",
        "hydro": {}, "options": {},
        "report": {"language": "zh", "data_origin": "synthetic_smoke"},
    }
    environment = Environment()
    environment.latexmk.path = shutil.which("latexmk")
    environment.xelatex.path = shutil.which("xelatex")
    results = {}
    for stage in stages():
        ctx = StageContext(layout=layout, config=settings, env=environment,
                           project_id=settings.get("project_id", "smoke"),
                           stage=stage.name)
        ctx.dir.mkdir(parents=True, exist_ok=True)
        plan = stage.plan(ctx)
        stage.run(ctx)
        results[stage.name] = {"plan": plan, "checks": list(stage.verify(ctx))}
    _RUN_CACHE[key] = results
    return results


# ------------------------------------------------------------------------- tests


class SyntheticDataTests(unittest.TestCase):
    """The numbers of the synthetic data, written out by hand."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.layout = HydroPaths(self.folder.name).run("run1")
        self.layout.ensure_run()
        build_synthetic_inputs(self.layout, self.layout.run_id)

    def _statistics(self):
        return C.read_csv_rows(self.layout.stage_dir("S11_validate")
                               / "scenario_statistics.csv") if False else None

    def test_routing_conserves_the_volume_of_the_excess(self):
        """The routed hydrograph carries the volume of the net rainfall."""
        increments = rain_increments(60.0, 60, WINDOW_MIN, DT_RAIN_MIN)
        cumulative, running = [], 0.0
        for value in increments:
            running += value
            cumulative.append(running)
        excess = scs_excess_mm(cumulative, 74.0)
        flows = route_hydrograph([excess[0]] + [excess[i] - excess[i - 1]
                                                for i in range(1, len(excess))], 2.0, 30.0)
        volume = trapezoid_volume(flows, DT_MIN * 60)
        expected = 1000.0 * 2.0 * excess[-1]
        self.assertAlmostEqual(expected, volume, delta=expected * 0.01)

    def test_net_rain_of_the_first_scenario(self):
        """The net rainfall of the 60 mm storm with CN 74."""
        increments = rain_increments(60.0, 60, WINDOW_MIN, DT_RAIN_MIN)
        cumulative, running = [], 0.0
        for value in increments:
            running += value
            cumulative.append(running)
        excess = scs_excess_mm(cumulative, 74.0)
        self.assertAlmostEqual(13.52214, excess[-1], places=4)
        self.assertAlmostEqual(17.84865, 0.2 * (25400.0 / 74.0 - 254.0), places=4)
        self.assertEqual(0.0, excess[0])

    def test_stage_s11_writes_statistics_and_qa(self):
        results = run_report_stages(self.layout, self.layout.run_id)
        self.assertIn("S11_validate", results)
        qa = C.load_json(self.layout.stage_dir("S11_validate") / "qa_results.json")
        self.assertEqual(6, len(qa["cases"]))
        self.assertIn("structure", qa["layers"])
        self.assertTrue(qa["counts"]["pass"] > 0)

    def test_peak_time_and_volume_match_the_hand_calculation(self):
        run_report_stages(self.layout, self.layout.run_id)
        rows = C.read_csv_rows(self.layout.stage_dir("S11_validate")
                               / "scenario_statistics.csv")
        row = next(item for item in rows
                   if item["scenario_id"] == "T100_D060" and item["bridge_id"] == "M2")
        increments = rain_increments(60.0, 60, WINDOW_MIN, DT_RAIN_MIN)
        cumulative, running = [], 0.0
        for value in increments:
            running += value
            cumulative.append(running)
        excess = scs_excess_mm(cumulative, 74.0)
        flows = route_hydrograph([excess[0]] + [excess[i] - excess[i - 1]
                                                for i in range(1, len(excess))], 2.0, 30.0)
        peak = max(flows)
        index = flows.index(peak)
        self.assertAlmostEqual(peak, float(row["Qpeak_m3s"]), places=6)
        self.assertEqual(DT_MIN * (index + 1), int(float(row["t_peak_min"])))
        self.assertAlmostEqual(trapezoid_volume(flows, DT_MIN * 60),
                               float(row["V_m3"]), places=4)

    def test_volume_matches_area_times_excess(self):
        run_report_stages(self.layout, self.layout.run_id)
        rows = C.read_csv_rows(self.layout.stage_dir("S11_validate")
                               / "scenario_statistics.csv")
        row = next(item for item in rows
                   if item["scenario_id"] == "T100_D060" and item["bridge_id"] == "M2")
        expected = 1000.0 * 2.0 * 13.52214
        deviation = abs(float(row["V_m3"]) - expected) / expected * 100.0
        self.assertLess(deviation, 1.0)

    def test_truncated_case_is_flagged(self):
        run_report_stages(self.layout, self.layout.run_id)
        rows = C.read_csv_rows(self.layout.stage_dir("S11_validate")
                               / "scenario_statistics.csv")
        row = next(item for item in rows
                   if item["scenario_id"] == "T100_D120" and item["bridge_id"] == "M5")
        expected = 1000.0 * 1.5 * 50.53906
        deviation = (expected - float(row["V_m3"])) / expected * 100.0
        self.assertGreater(deviation, 5.0)

    def test_peak_only_case_has_no_peak_time_and_no_volume(self):
        run_report_stages(self.layout, self.layout.run_id)
        rows = C.read_csv_rows(self.layout.stage_dir("S11_validate")
                               / "scenario_statistics.csv")
        row = next(item for item in rows
                   if item["scenario_id"] == "T100_D120" and item["bridge_id"] == "M2")
        self.assertEqual("peak_only", row["evidence_status"])
        self.assertEqual("", row["t_peak_min"])
        self.assertEqual("", row["V_m3"])
        self.assertTrue(row["Qpeak_m3s"])

    def test_not_run_is_not_zero_flow(self):
        run_report_stages(self.layout, self.layout.run_id)
        rows = C.read_csv_rows(self.layout.stage_dir("S11_validate")
                               / "scenario_statistics.csv")
        row = next(item for item in rows
                   if item["scenario_id"] == "T100_D180" and item["bridge_id"] == "M2")
        self.assertEqual("not_run", row["evidence_status"])
        self.assertEqual("", row["Qpeak_m3s"])
        self.assertEqual("", row["V_m3"])
        self.assertEqual("", row["t_peak_min"])

    def test_envelope_reports_the_controlling_duration(self):
        run_report_stages(self.layout, self.layout.run_id)
        rows = C.read_csv_rows(self.layout.stage_dir("S12_summarise")
                               / "bridge_envelopes.csv")
        row = next(item for item in rows if item["bridge_id"] == "M2")
        self.assertEqual("60;120", row["tested_durations_min"])
        self.assertEqual("yes", row["at_scan_boundary"])
        self.assertEqual("peak_only", row["envelope_evidence_status"])

    def test_area_audit_has_three_columns_and_a_diagnostic_evidence(self):
        run_report_stages(self.layout, self.layout.run_id)
        rows = C.read_csv_rows(self.layout.stage_dir("S12_summarise") / "area_audit.csv")
        row = next(item for item in rows
                   if item["bridge_id"] == "M2" and item["scenario_id"] == "T100_D060")
        self.assertAlmostEqual(2.05, float(row["area_geometry_km2"]), places=4)
        self.assertAlmostEqual(2.0, float(row["area_hms_input_km2"]), places=4)
        self.assertTrue(row["area_diagnostic_km2"])
        self.assertEqual("diagnostic_only", row["area_diagnostic_evidence"])

    def test_payload_is_the_only_source_of_the_report_numbers(self):
        run_report_stages(self.layout, self.layout.run_id)
        payload = C.load_json(self.layout.stage_dir("S12_summarise")
                              / "report_payload.json")
        self.assertEqual(6, payload["counts"]["cases"])
        self.assertEqual(3, payload["counts"]["cases_complete"])
        self.assertEqual(1, payload["counts"]["cases_peak_only"])
        self.assertEqual(2, payload["counts"]["cases_not_run"])
        self.assertIn("note", payload["display_precision"])
        for case in payload["statistics"]:
            self.assertIn("Qpeak_text", case)
            self.assertIn("V_text", case)

    def test_auto_values_macro_names_have_no_digits(self):
        run_report_stages(self.layout, self.layout.run_id)
        text = (self.layout.stage_dir("S12_summarise") / "auto_values.tex").read_text(
            encoding="utf-8")
        import re
        names = re.findall(r"\\newcommand\{\\([^}]+)\}", text)
        self.assertTrue(names)
        for name in names:
            self.assertTrue(name.isalpha(), name)

    def test_release_manifest_lists_the_delivered_pdf(self):
        run_report_stages(self.layout, self.layout.run_id)
        manifest = C.load_json(self.layout.stage_dir("S15_release")
                               / "release_manifest.json")
        pdfs = manifest["sections"]["pdf"]
        self.assertTrue(pdfs)
        digest = C.sha256_file(self.layout.stage_dir("S14_report") / "report.pdf")
        self.assertIn(digest["sha256"], [item["sha256"] for item in pdfs])
        summary = C.load_json(self.layout.stage_dir("S15_release") / "qa_summary.json")
        self.assertEqual(digest["sha256"], summary["pdf"]["sha256"])


class LatexTests(unittest.TestCase):
    """The escaping and the placeholder scan."""

    def test_special_characters_are_escaped(self):
        self.assertEqual(r"a\_b", escape_latex("a_b"))
        self.assertEqual(r"100\%", escape_latex("100%"))
        self.assertEqual(r"A\&B", escape_latex("A&B"))
        self.assertEqual(r"\#1", escape_latex("#1"))
        self.assertEqual(r"\$", escape_latex("$"))
        self.assertEqual(r"a\textbackslash{}b", escape_latex("a\\b"))
        self.assertEqual(r"\{x\}", escape_latex("{x}"))
        self.assertEqual(r"\textasciitilde{}", escape_latex("~"))
        self.assertEqual(r"\textasciicircum{}", escape_latex("^"))

    def test_escaping_is_not_applied_twice(self):
        self.assertEqual(r"100\%", escape_latex(r"100\%"))
        self.assertEqual(r"a\_b\&c", escape_latex(r"a\_b\&c"))
        self.assertEqual(r"\textbackslash{}x", escape_latex(r"\textbackslash{}x"))

    def test_chinese_text_survives_the_escaping(self):
        self.assertEqual("洪峰流量 12.5 m³/s", escape_latex("洪峰流量 12.5 m³/s"))

    def test_placeholder_scan_finds_unreplaced_values(self):
        self.assertTrue(scan_placeholders("value ((* x *))"))
        self.assertTrue(scan_placeholders("{{ x }}"))
        self.assertFalse(scan_placeholders(r"\newcommand{\PeakPeak}{1.0}"))

    def test_macro_names_have_no_digits_or_underscores(self):
        name = summarise.macro_name("M2")
        self.assertTrue(name.isalpha())
        self.assertNotIn("_", name)


class EvaluationUnitTests(unittest.TestCase):
    """The pure functions of S11 and S12 on hand-made data."""

    def _rows(self, values, pathname="/FAMIDAS/HYDRO/T100_D060/FLOW/M2"):
        rows = []
        for index, value in enumerate(values):
            rows.append({"run_id": "r1", "scenario_id": "T100_D060", "bridge_id": "M2",
                         "datetime": "2000-01-01T00:00:00", "elapsed_min": str(5 * (index + 1)),
                         "Q_m3s": "" if value is None else str(value), "units": "M3/S",
                         "data_type": "INST-VAL", "source_file_sha256": "b" * 64,
                         "pathname": pathname})
        return rows

    def _scenario(self):
        return [{"scenario_id": "T100_D060", "T_year": "100", "D_min": "60",
                 "rain_pattern": "uniform", "rain_policy": "formula_full_precision",
                 "dt_rain_min": "5", "dt_compute_min": "5",
                 "start": "2000-01-01T00:00:00", "end": "2000-01-01T01:00:00",
                 "basin_name": "Bridge_Basin", "met_name": "Met_T100_D060",
                 "control_name": "C_1h_5min", "gage_name": "P_T100_D060",
                 "run_name": "R_T100_D060", "evidence_status": "complete",
                 "rain_total_mm": "60.0"}]

    def _parameter(self):
        return [{"bridge_id": "M2", "hms_name": "S_M2", "area_geometry_km2": "2.05",
                 "area_hms_input_km2": "2.0", "area_basis": "gis_planar",
                 "longest_path_m": "1200", "path_status": "ok", "z_up_m": "180",
                 "z_out_m": "120", "path_slope_m_m": "0.05", "basin_slope_pct": "4.2",
                 "z_min_m": "120", "z_mean_m": "150", "z_max_m": "180", "cn": "74",
                 "ia_mm": "", "impervious_pct": "0", "lag_min": "30", "prf": "484",
                 "baseflow": "none", "parameter_source": "inherited",
                 "review_status": "checked"}]

    def _rain(self):
        return {"T100_D060": validate.Rain("T100_D060",
                                           increments=[5.0] * 12, elapsed=[5.0 * (i + 1) for i in range(12)])}

    def test_missing_measurement_keeps_the_peak_and_drops_the_volume(self):
        cases, log = validate.evaluate(self._rows([1.0, None, 3.0]), self._scenario(),
                                       self._parameter(), self._rain(),
                                       validate.load_policy(), run_id="r1")
        case = cases[0]
        self.assertEqual("peak_only", case.evidence_status)
        self.assertEqual(3.0, case.qpeak)
        self.assertIsNone(case.t_peak)
        self.assertIsNone(case.volume)
        self.assertEqual([10.0], case.missing_points)

    def test_peak_time_ties_take_the_first_occurrence(self):
        cases, _log = validate.evaluate(self._rows([1.0, 3.0, 3.0, 1.0]), self._scenario(),
                                         self._parameter(), self._rain(),
                                         validate.load_policy(), run_id="r1")
        case = cases[0]
        self.assertEqual(3.0, case.qpeak)
        self.assertEqual(10.0, case.t_peak)
        self.assertEqual([10.0, 15.0], case.tie_range)

    def test_an_excess_pathname_is_not_mixed_into_the_flow_series(self):
        rows = self._rows([0.0, 2.0, 4.0])
        rows += self._rows([0.0, 1.0, 2.0],
                           pathname="/FAMIDAS/HYDRO/T100_D060/EXCESS/M2")
        cases, _log = validate.evaluate(rows, self._scenario(), self._parameter(),
                                        self._rain(), validate.load_policy(), run_id="r1")
        case = cases[0]
        self.assertEqual(4.0, case.qpeak)
        self.assertEqual(3, case.samples)
        self.assertEqual(3.0, case.hms_excess_mm)

    def test_envelope_inside_the_scan_has_no_boundary_flag(self):
        cases = [
            {"bridge_id": "M2", "hms_name": "S_M2", "scenario_id": "T100_D060",
             "T_year": "100", "D_min": "60", "Qpeak_m3s": 5.0, "evidence_status": "complete",
             "parameter_set_id": "ps1"},
            {"bridge_id": "M2", "hms_name": "S_M2", "scenario_id": "T100_D090",
             "T_year": "100", "D_min": "90", "Qpeak_m3s": 7.0, "evidence_status": "complete",
             "parameter_set_id": "ps1"},
            {"bridge_id": "M2", "hms_name": "S_M2", "scenario_id": "T100_D120",
             "T_year": "100", "D_min": "120", "Qpeak_m3s": 6.0, "evidence_status": "complete",
             "parameter_set_id": "ps1"},
        ]
        scenarios = [{"scenario_id": f"T100_D{duration:03d}", "T_year": "100",
                      "D_min": str(duration), "rain_pattern": "uniform",
                      "rain_policy": "formula_full_precision",
                      "dt_compute_min": "5"} for duration in (60, 90, 120)]
        envelopes = summarise.build_envelopes(cases, scenarios, "ps1")
        self.assertEqual(1, len(envelopes))
        self.assertEqual(90, envelopes[0]["controlling_D_min"])
        self.assertEqual("no", envelopes[0]["at_scan_boundary"])
        self.assertEqual("60;90;120", envelopes[0]["tested_durations_min"])

    def test_envelopes_of_different_parameter_versions_are_not_mixed(self):
        cases = [
            {"bridge_id": "M2", "hms_name": "S_M2", "scenario_id": "T100_D060",
             "T_year": "100", "D_min": "60", "Qpeak_m3s": 5.0, "evidence_status": "complete",
             "parameter_set_id": "ps1"},
            {"bridge_id": "M2", "hms_name": "S_M2", "scenario_id": "T100_D120",
             "T_year": "100", "D_min": "120", "Qpeak_m3s": 9.0, "evidence_status": "complete",
             "parameter_set_id": "ps2"},
        ]
        scenarios = [{"scenario_id": "T100_D060", "T_year": "100", "D_min": "60",
                      "rain_pattern": "uniform", "rain_policy": "formula_full_precision",
                      "dt_compute_min": "5"},
                     {"scenario_id": "T100_D120", "T_year": "100", "D_min": "120",
                      "rain_pattern": "uniform", "rain_policy": "formula_full_precision",
                      "dt_compute_min": "5"}]
        envelopes = summarise.build_envelopes(cases, scenarios, "ps1")
        self.assertEqual(2, len(envelopes))
        self.assertEqual({"ps1", "ps2"}, {item["parameter_set_id"] for item in envelopes})


@unittest.skipUnless(HAS_LATEX, "本机未安装 latexmk/xelatex")
class EndToEndTests(unittest.TestCase):
    """The whole chain on synthetic data."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.layout = HydroPaths(self.folder.name).run("run1")
        self.layout.ensure_run()
        build_synthetic_inputs(self.layout, self.layout.run_id)

    def test_stages_produce_a_pdf(self):
        results = run_report_stages(self.layout, self.layout.run_id)
        pdf = self.layout.stage_dir("S14_report") / "report.pdf"
        self.assertTrue(pdf.is_file())
        with pdf.open("rb") as stream:
            self.assertEqual(b"%PDF", stream.read(4))
        pages = C.load_json(self.layout.stage_dir("S14_report")
                            / "build_report.json")["pdf_pages"]
        self.assertGreater(pages, 1)
        for name in ("S11_validate", "S12_summarise", "S13_figures", "S14_report",
                     "S15_release"):
            self.assertIn(name, results)
            for check in results[name]["checks"]:
                self.assertNotEqual("fail", check.status, f"{name}:{check.id} {check.detail}")

    def test_figures_are_vector_pdf(self):
        run_report_stages(self.layout, self.layout.run_id)
        manifest = C.load_json(self.layout.stage_dir("S13_figures")
                               / "figures_manifest.json")
        self.assertTrue(manifest["figures"])
        for entry in manifest["figures"]:
            target = self.layout.stage_dir("S13_figures") / entry["file"]
            self.assertTrue(target.is_file())
            with target.open("rb") as stream:
                self.assertEqual(b"%PDF", stream.read(4))


if __name__ == "__main__":
    unittest.main()
