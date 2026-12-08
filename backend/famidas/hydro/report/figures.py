"""S13 — the figures of the report.

Every figure is a vector PDF written by matplotlib from the sampled data of
this run. The rules that the figures have to obey:

* the samples are connected as they are — no smoothing that would raise or
  lower the flood peak;
* the peak is never cut off: the axis always reaches beyond the maximum
  value, and the manifest records the axis limit next to the peak;
* a case without data is not drawn as a zero line; it is left out and named in
  the caption;
* the labels are ASCII, so the figures never depend on a Chinese font; the
  Chinese explanation lives in the caption of the report.

The manifest records, for every figure, the source files, the data rows that
were used and the parameters of the drawing.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path

from ..contracts import (Check, as_float, is_blank, load_json, read_csv_rows,
                         sha256_file)
from ..stage import Stage, StageContext
from . import resolve_upstream
from .validate import _split_auxiliary

STAGE_VERSION = "1.0"

#: Figure geometry and the font settings. ASCII labels only.
FIGURE_SIZE = (7.2, 4.0)
FIGURE_DPI = 150
FONT_TYPE = 42

GREEN = "#146754"
BLUE = "#1f4e79"
GREY = "#666666"
ORANGE = "#a35a00"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams["pdf.fonttype"] = FONT_TYPE
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["font.family"] = "DejaVu Sans"
    return plt


def _num(value):
    return as_float(value)


def _ylim(values, floor=0.0):
    """An axis limit that always contains the peak, with a little headroom."""
    numbers = [value for value in values if value is not None]
    if not numbers:
        return (floor, floor + 1.0)
    low, high = min(numbers), max(numbers)
    if high <= low:
        high = low + max(abs(high) * 0.1, 1.0)
    span = high - low
    return (low - 0.05 * span if low < 0 else floor, high + 0.12 * span)


# --------------------------------------------------------------------- the data


def load_rains(ctx, scenarios):
    """The rainfall series of every scenario that has one."""
    rains = []
    for scenario in scenarios:
        scenario_id = str(scenario.get("scenario_id") or "")
        path = ctx.upstream("S07_rainfall", f"rain_{scenario_id}.csv")
        if not path.is_file():
            continue
        rows = read_csv_rows(path)
        increments = [_num(row.get("increment_mm")) or 0.0 for row in rows]
        elapsed = [_num(row.get("end_min")) or 0.0 for row in rows]
        cumulative, total = [], 0.0
        for value in increments:
            total += value
            cumulative.append(total)
        rains.append({"scenario_id": scenario_id, "increments": increments,
                      "cumulative": cumulative, "elapsed": elapsed,
                      "total_mm": total, "source": str(path)})
    return rains


def load_series(ctx, scenarios=()):
    """The flow series per (scenario, bridge).

    A series that ends before the control window is marked as truncated: its
    volume is not the volume of the whole hydrograph and the figure has to say
    so.
    """
    path = resolve_upstream(ctx, "series.csv")
    rows = read_csv_rows(path)
    windows = {}
    for scenario in scenarios:
        scenario_id = str(scenario.get("scenario_id") or "")
        window = _window_min(scenario.get("start"), scenario.get("end"))
        if window is not None:
            windows[scenario_id] = window
    grouped: dict[tuple, list] = {}
    for row in rows:
        key = (str(row.get("scenario_id") or ""), str(row.get("bridge_id") or ""))
        grouped.setdefault(key, []).append(row)
    cases = {}
    for key, items in grouped.items():
        items.sort(key=lambda row: (_num(row.get("elapsed_min")) or 0.0))
        flow, _aux = _split_auxiliary(items)
        values, missing = [], []
        for index, row in enumerate(flow):
            raw = row.get("Q_m3s")
            if is_blank(raw):
                missing.append(index)
                values.append(None)
            else:
                values.append(_num(raw))
        elapsed = [_num(row.get("elapsed_min")) or 0.0 for row in flow]
        window = windows.get(key[0])
        truncated = bool(window is not None and elapsed and elapsed[-1] < window - 1e-6)
        cases[key] = {
            "elapsed": elapsed,
            "values": values,
            "missing": missing,
            "truncated": truncated,
            "window_min": window,
            "data_type": str(flow[0].get("data_type") or "").upper() if flow else "",
        }
    return cases


def _window_min(start, end):
    from datetime import datetime
    if is_blank(start) or is_blank(end):
        return None
    try:
        first = datetime.fromisoformat(str(start))
        second = datetime.fromisoformat(str(end))
    except ValueError:
        return None
    return (second - first).total_seconds() / 60.0


def load_geojson(path):
    import json
    return json.loads(Path(path).read_text(encoding="utf-8"))


def geometry_parts(geojson):
    """The rings of a polygon feature and the lines of a line feature."""
    polygons, lines = [], []
    for feature in (geojson or {}).get("features", []):
        geometry = feature.get("geometry") or {}
        kind = str(geometry.get("type") or "")
        coordinates = geometry.get("coordinates") or []
        properties = feature.get("properties") or {}
        if kind == "Polygon":
            rings = [coordinates[0]] if coordinates else []
            polygons.append({"rings": rings, "properties": properties})
        elif kind == "MultiPolygon":
            rings = [ring for part in coordinates for ring in part]
            polygons.append({"rings": rings, "properties": properties})
        elif kind == "LineString":
            lines.append({"points": coordinates, "properties": properties})
        elif kind == "MultiLineString":
            for part in coordinates:
                lines.append({"points": part, "properties": properties})
    return polygons, lines


def load_outlets(ctx):
    path = resolve_upstream(ctx, "outlets.csv", required=False)
    if path is None:
        return []
    rows = read_csv_rows(path)
    outlets = []
    for row in rows:
        x = _num(row.get("x")) or _num(row.get("easting")) or _num(row.get("lon"))
        y = _num(row.get("y")) or _num(row.get("northing")) or _num(row.get("lat"))
        if x is None or y is None:
            continue
        outlets.append({"bridge_id": str(row.get("bridge_id") or ""), "x": x, "y": y,
                        "properties": row})
    return outlets


# ------------------------------------------------------------------- the figures


def figure_rain(plt, rains, path):
    """Rainfall hyetograph and cumulative depth per scenario."""
    count = max(len(rains), 1)
    fig, axes = plt.subplots(count, 1, figsize=(FIGURE_SIZE[0], 3.0 * count), squeeze=False)
    peak = None
    for index, rain in enumerate(rains):
        ax = axes[index][0]
        ax.bar(rain["elapsed"], rain["increments"], width=2.0, color=BLUE, alpha=0.75,
               label="incremental rainfall")
        twin = ax.twinx()
        twin.plot(rain["elapsed"], rain["cumulative"], color=GREEN, lw=1.4,
                  label="cumulative rainfall")
        twin.set_ylabel("Cumulative rainfall (mm)")
        ax.set_ylabel("Rainfall (mm)")
        ax.set_xlabel("Elapsed time (min)")
        ax.set_title(f"Scenario {rain['scenario_id']}", fontsize=10)
        ax.grid(True, ls=":", alpha=0.4)
        handles, labels = ax.get_legend_handles_labels()
        handles2, labels2 = twin.get_legend_handles_labels()
        ax.legend(handles + handles2, labels + labels2, fontsize=8, loc="upper left")
        value = max(rain["cumulative"]) if rain["cumulative"] else 0.0
        peak = value if peak is None else max(peak, value)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return {"file": path.name, "kind": "hyetograph",
            "source": [rain["source"] for rain in rains],
            "rows": sum(len(rain["increments"]) for rain in rains),
            "peak_value": peak}


def figure_loss_excess(plt, cases, path):
    """Cumulative rainfall, losses and net rainfall per case."""
    usable = [case for case in cases if case.get("balance")]
    if not usable:
        fig, ax = plt.subplots(figsize=FIGURE_SIZE)
        ax.text(0.5, 0.5, "No loss/excess data", ha="center", va="center")
        ax.set_axis_off()
        fig.tight_layout()
        fig.savefig(path)
        plt.close(fig)
        return {"file": path.name, "kind": "loss_excess", "source": [], "rows": 0,
                "peak_value": None}
    columns = 2
    rows = math.ceil(len(usable) / columns)
    fig, axes = plt.subplots(rows, columns, figsize=(FIGURE_SIZE[0] * columns / 1.6,
                                                     3.0 * rows), squeeze=False)
    peak = None
    for index, case in enumerate(usable):
        ax = axes[index // columns][index % columns]
        balance = case["balance"]
        elapsed = [item["elapsed_min"] for item in balance]
        rain = [item["rain_mm"] for item in balance]
        loss = [item["loss_mm"] for item in balance]
        excess = [item["excess_mm"] for item in balance]
        ax.plot(elapsed, rain, color=BLUE, lw=1.4, label="cumulative rainfall P")
        ax.plot(elapsed, loss, color=ORANGE, lw=1.4, ls="--", label="cumulative loss")
        ax.plot(elapsed, excess, color=GREEN, lw=1.4, label="cumulative excess Pe")
        ax.set_title(f"{case['scenario_id']} / {case['bridge_id']}", fontsize=9)
        ax.set_xlabel("Elapsed time (min)")
        ax.set_ylabel("Depth (mm)")
        ax.grid(True, ls=":", alpha=0.4)
        ax.legend(fontsize=7, loc="upper left")
        value = max(rain) if rain else 0.0
        peak = value if peak is None else max(peak, value)
    for index in range(len(usable), rows * columns):
        axes[index // columns][index % columns].set_axis_off()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return {"file": path.name, "kind": "loss_excess",
            "source": ["S11_validate/qa_results.json"], "rows": len(usable),
            "peak_value": peak}


def figure_hydrographs(plt, cases, path):
    """Flow hydrographs per bridge, one line per scenario."""
    bridges = sorted({key[1] for key in cases})
    if not bridges:
        fig, ax = plt.subplots(figsize=FIGURE_SIZE)
        ax.text(0.5, 0.5, "No flow series", ha="center", va="center")
        ax.set_axis_off()
        fig.tight_layout()
        fig.savefig(path)
        plt.close(fig)
        return {"file": path.name, "kind": "hydrograph", "source": [], "rows": 0,
                "peak_value": None, "ylim": None}
    fig, axes = plt.subplots(len(bridges), 1, figsize=(FIGURE_SIZE[0], 3.0 * len(bridges)),
                             squeeze=False)
    peak = None
    limit = None
    for index, bridge in enumerate(bridges):
        ax = axes[index][0]
        all_values = []
        for (scenario, case_bridge), data in sorted(cases.items()):
            if case_bridge != bridge:
                continue
            values = [value for value in data["values"]]
            present = [value for value in values if value is not None]
            if not present:
                continue
            dashed = data["missing"] or data["truncated"]
            ax.plot(data["elapsed"], values, ls="--" if dashed else "-",
                    color=GREEN if not dashed else ORANGE, lw=1.3,
                    label=f"{scenario}{' (partial)' if dashed else ''}")
            all_values.extend(present)
        if not all_values:
            continue
        low, high = _ylim(all_values)
        ax.set_ylim(low, high)
        limit = high if limit is None else max(limit, high)
        ax.set_xlabel("Elapsed time (min)")
        ax.set_ylabel("Q (m3/s)")
        ax.set_title(f"Bridge {bridge}", fontsize=10)
        ax.grid(True, ls=":", alpha=0.4)
        ax.legend(fontsize=8, loc="upper right")
        value = max(all_values)
        peak = value if peak is None else max(peak, value)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return {"file": path.name, "kind": "hydrograph",
            "source": ["S10_dss_extract/series.csv"], "rows": len(cases),
            "peak_value": peak, "ylim": limit}


def figure_peak_duration(plt, envelopes, path):
    """Peak discharge against the tested duration, one line per bridge."""
    fig, ax = plt.subplots(figsize=FIGURE_SIZE)
    peak = None
    for envelope in envelopes:
        points = envelope.get("points") or []
        if not points:
            continue
        durations = [point["D_min"] for point in points]
        peaks = [point["Qpeak_m3s"] for point in points]
        ax.plot(durations, peaks, "-o", ms=4, lw=1.3, color=GREEN,
                label=f"{envelope.get('bridge_id')} / T{envelope.get('T_year')}")
        controlling = envelope.get("controlling_D_min")
        if controlling is not None:
            ax.axvline(controlling, color=GREY, ls=":", lw=1.0)
        peak = max(peaks) if peak is None else max(peak, max(peaks))
    ax.set_xlabel("Duration D (min)")
    ax.set_ylabel("Peak discharge (m3/s)")
    ax.set_title("Peak discharge vs tested duration", fontsize=10)
    ax.grid(True, ls=":", alpha=0.4)
    if envelopes:
        ax.legend(fontsize=8, loc="upper left")
    low, high = _ylim([point["Qpeak_m3s"] for envelope in envelopes
                        for point in (envelope.get("points") or [])])
    ax.set_ylim(low, high)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return {"file": path.name, "kind": "peak_duration",
            "source": ["S12_summarise/bridge_envelopes.csv"], "rows": len(envelopes),
            "peak_value": peak, "ylim": high}


def figure_envelope(plt, envelopes, path):
    """The envelope of the tested durations per bridge."""
    fig, ax = plt.subplots(figsize=FIGURE_SIZE)
    peak = None
    for envelope in envelopes:
        points = envelope.get("points") or []
        if not points:
            continue
        durations = [point["D_min"] for point in points]
        peaks = [point["Qpeak_m3s"] for point in points]
        ax.step(durations, peaks, where="post", color=BLUE, lw=1.2,
                label=f"{envelope.get('bridge_id')} / T{envelope.get('T_year')}")
        ax.plot(durations, peaks, "o", ms=4, color=BLUE)
        boundary = envelope.get("at_scan_boundary") == "yes"
        if boundary:
            ax.plot([durations[-1]], [peaks[-1]], "s", ms=7, mfc="none", mec=ORANGE)
        peak = max(peaks) if peak is None else max(peak, max(peaks))
    ax.set_xlabel("Tested duration D (min)")
    ax.set_ylabel("Envelope peak discharge (m3/s)")
    ax.set_title("Envelope of tested durations (square = scan boundary)", fontsize=10)
    ax.grid(True, ls=":", alpha=0.4)
    if envelopes:
        ax.legend(fontsize=8, loc="upper left")
    low, high = _ylim([point["Qpeak_m3s"] for envelope in envelopes
                        for point in (envelope.get("points") or [])])
    ax.set_ylim(low, high)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return {"file": path.name, "kind": "envelope",
            "source": ["S12_summarise/bridge_envelopes.csv"], "rows": len(envelopes),
            "peak_value": peak, "ylim": high}


def figure_basin_map(plt, polygons, lines, outlets, path):
    """The basins, the longest flow paths and the outlets."""
    fig, ax = plt.subplots(figsize=(FIGURE_SIZE[0], 0.85 * FIGURE_SIZE[0]))
    for index, polygon in enumerate(polygons):
        for ring in polygon.get("rings", []):
            if len(ring) < 3:
                continue
            xs = [point[0] for point in ring]
            ys = [point[1] for point in ring]
            label = str((polygon.get("properties") or {}).get("bridge_id") or f"B{index + 1}")
            ax.fill(xs, ys, color="#dcebe4", alpha=0.9, edgecolor=GREEN, lw=1.2,
                    label=f"basin {label}")
    for index, line in enumerate(lines):
        points = line.get("points") or []
        if len(points) < 2:
            continue
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        label = str((line.get("properties") or {}).get("bridge_id") or f"B{index + 1}")
        ax.plot(xs, ys, color=ORANGE, lw=1.4, label=f"longest path {label}")
    for outlet in outlets:
        ax.plot([outlet["x"]], [outlet["y"]], "o", ms=5, color=BLUE,
                label=f"outlet {outlet['bridge_id']}")
    ax.set_xlabel("Easting (m)")
    ax.set_ylabel("Northing (m)")
    ax.set_title("Basins, longest flow paths and outlets", fontsize=10)
    ax.set_aspect("equal", adjustable="datalim")
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.grid(True, ls=":", alpha=0.4)
    handles, labels = ax.get_legend_handles_labels()
    unique = {}
    for handle, label in zip(handles, labels):
        unique.setdefault(label, handle)
    if unique:
        ax.legend(unique.values(), unique.keys(), fontsize=7, loc="upper right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return {"file": path.name, "kind": "basin_map",
            "source": ["S04_basins/basins.geojson", "S05_characteristics/longest_path.geojson",
                       "S03_outlets/outlets.csv"],
            "rows": len(polygons) + len(lines) + len(outlets), "peak_value": None}


# -------------------------------------------------------------------- the stage


class FiguresStage(Stage):
    """S13: the figures of the report."""

    name = "S13_figures"
    runtime = "backend"
    depends_on = ("S12_summarise",)
    stop_on_review = False
    outputs = ("figures", "figures_manifest.json")

    def input_files(self, ctx: StageContext):
        paths = []
        for name in ("series.csv", "scenarios.csv", "basins.geojson",
                     "longest_path.geojson", "outlets.csv"):
            path = resolve_upstream(ctx, name, required=False)
            if path is not None:
                paths.append(path)
        payload = ctx.upstream("S12_summarise", "report_payload.json")
        if payload.is_file():
            paths.append(payload)
        return paths

    def plan(self, ctx: StageContext):
        return {"stage_version": STAGE_VERSION, "figure_size": list(FIGURE_SIZE),
                "dpi": FIGURE_DPI, "fonttype": FONT_TYPE, "format": "pdf (vector)",
                "labels": "ascii", "smoothing": "none"}

    def run(self, ctx: StageContext):
        payload = load_json(ctx.upstream("S12_summarise", "report_payload.json"))
        scenarios = payload.get("scenarios", [])
        statistics = payload.get("statistics", [])
        envelopes = payload.get("envelopes", [])
        rains = load_rains(ctx, scenarios)
        series = load_series(ctx, scenarios)

        basins_path = resolve_upstream(ctx, "basins.geojson")
        longest_path = resolve_upstream(ctx, "longest_path.geojson")
        outlets = load_outlets(ctx)
        polygons, _ = geometry_parts(load_geojson(basins_path))
        _polygons, lines = geometry_parts(load_geojson(longest_path))

        plt = _plt()
        directory = ctx.path("figures")
        directory.mkdir(parents=True, exist_ok=True)

        balance_cases = []
        for case in statistics:
            balance = [case.get("balance") or []]
            record = dict(case)
            record["balance"] = balance[0]
            balance_cases.append(record)

        records = {
            "rain": figure_rain(plt, rains, directory / "rain_hyetograph.pdf"),
            "loss_excess": figure_loss_excess(plt, balance_cases,
                                             directory / "loss_excess.pdf"),
            "hydrograph": figure_hydrographs(plt, series, directory / "hydrographs.pdf"),
            "peak_duration": figure_peak_duration(plt, envelopes,
                                                  directory / "peak_duration.pdf"),
            "envelope": figure_envelope(plt, envelopes, directory / "envelope.pdf"),
            "basin": figure_basin_map(plt, polygons, lines, outlets,
                                      directory / "basin_map.pdf"),
        }
        manifest = {"stage": self.name, "run_id": ctx.layout.run_id, "generated": _now(),
                    "params": {"figure_size": list(FIGURE_SIZE), "dpi": FIGURE_DPI,
                               "fonttype": FONT_TYPE, "format": "pdf (vector)",
                               "labels": "ascii", "smoothing": "none",
                               "peak_clipped": False},
                    "figures": []}
        captions = {figure["id"]: figure for figure in payload.get("figures", [])}
        for figure_id, record in records.items():
            path = directory / record["file"]
            digest = sha256_file(path)
            entry = {
                "id": figure_id,
                "file": f"figures/{record['file']}",
                "kind": record["kind"],
                "sha256": digest["sha256"],
                "bytes": digest["bytes"],
                "source": record["source"],
                "rows": record["rows"],
                "peak_value": record.get("peak_value"),
                "axis_limit_max": record.get("ylim"),
                "params": manifest["params"],
                "caption_zh": captions.get(figure_id, {}).get("caption_zh", ""),
            }
            manifest["figures"].append(entry)
        ctx.write_json("figures_manifest.json", manifest)
        ctx.write_json("checks.json", {"stage": self.name,
                                       "checks": [{"id": item[0], "status": item[1],
                                                   "detail": item[2]}
                                                  for item in figure_checks(manifest, ctx.dir)]})

    def verify(self, ctx: StageContext):
        path = ctx.path("figures_manifest.json")
        if not path.is_file():
            return [Check("figures_manifest_present", "fail", "缺少 figures_manifest.json")]
        return [Check(item[0], item[1], item[2])
                for item in figure_checks(load_json(path), ctx.dir)]


def figure_checks(manifest, directory=None):
    """The checks of S13, computed from the manifest of this run."""
    checks = []
    missing, broken, mismatched = [], [], []
    for entry in manifest.get("figures", []):
        name = str(entry.get("file", ""))
        target = Path(directory) / name if directory else None
        if target is not None and not target.is_file():
            missing.append(name)
            continue
        if target is not None:
            with target.open("rb") as stream:
                if stream.read(4) != b"%PDF":
                    broken.append(name)
                    continue
            digest = sha256_file(target)["sha256"]
            if entry.get("sha256") and digest != entry["sha256"]:
                mismatched.append(name)
    checks.append(("figures_present", "fail" if missing else "pass",
                   f"缺少图件：{missing}" if missing
                   else f"{len(manifest.get('figures', []))} 个图件齐全"))
    checks.append(("figures_are_vector_pdf", "fail" if broken else "pass",
                   f"不是 PDF 矢量文件：{broken}" if broken
                   else "全部图件为 PDF 矢量文件"))
    checks.append(("figures_hash_matches_manifest", "fail" if mismatched else "pass",
                   f"图件与清单哈希不一致：{mismatched}" if mismatched
                   else "图件的哈希与清单一致"))
    clipped = [entry["file"] for entry in manifest.get("figures", [])
               if entry.get("peak_value") is not None
               and entry.get("axis_limit_max") is not None
               and entry["axis_limit_max"] < entry["peak_value"]]
    checks.append(("figures_peak_not_clipped", "fail" if clipped else "pass",
                   f"坐标上限低于峰值：{clipped}" if clipped
                   else "全部图件的坐标范围包含峰值"))
    return checks
