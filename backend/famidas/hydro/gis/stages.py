"""GIS stages S00-S05 of the hydrology module.

Each stage writes only into its own directory and reads the products of the
earlier stages through ``ctx.upstream``. The rules that decide a value - the
threshold conversion and the outlet snapping - live here as pure functions so
that they can be unit tested without QGIS.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from ..contracts import (Check, ContractError, as_float, read_csv_rows,
                         sha256_file, write_csv_rows)
from ..stage import Stage, StageContext
from .runner import GisError, QgisRunner

#: Columns of ``data_register.csv`` (S00).
INVENTORY_FIELDS = ("item_id", "role", "path", "sha256", "bytes", "hash_kind", "format",
                    "crs", "width", "height", "res_x_m", "res_y_m", "band_count",
                    "band_type", "nodata", "row_count", "status", "detail")

#: Columns of ``outlets.csv`` (S03) - fixed by the manual.
OUTLET_FIELDS = ("bridge_id", "hms_name", "x_raw", "y_raw", "x_snap", "y_snap", "snap_m",
                  "snap_method", "acc_cells", "area_est_km2", "review_status", "reason")

#: Columns of ``gis_parameters.csv`` (S05) - fixed by the HMS side.
GIS_PARAMETER_FIELDS = ("bridge_id", "hms_name", "area_geometry_km2", "area_ellipsoid_km2",
                        "area_basis", "longest_path_m", "path_status", "z_up_m", "z_out_m",
                        "path_slope_m_m", "slope_10_85_m_m", "basin_slope_pct", "z_min_m",
                        "z_mean_m", "z_max_m", "grid_id")

#: A planar area and the ellipsoidal area differ by well under one percent on
#: a few square kilometres; anything above that is a reason to look again.
AREA_TOLERANCE_PCT = 2.0


# --------------------------------------------------------------------- rules
def threshold_cells(area_km2, dx, dy):
    """Number of cells that correspond to ``area_km2`` on a ``dx`` x ``dy`` grid.

    The threshold is the *unrounded* cell area of the working grid; rounding
    the cell size first would move the threshold of a small basin by several
    percent, which is enough to lose a small bridge.
    """
    cell = abs(float(dx)) * abs(float(dy))
    if cell <= 0:
        raise ValueError("像元面积必须为正")
    area = float(area_km2)
    if area <= 0:
        raise ValueError("阈值面积必须为正")
    return int(math.ceil(area * 1e6 / cell))


def select_outlet(raw_x, raw_y, candidates, max_m, manual=None, manual_acc=None,
                  nearest_accumulating=None):
    """Resolve the outlet point of one bridge.

    A manual snap (``x_snap`` / ``y_snap``) is adopted as it is and only the
    offset is recorded. Otherwise the *nearest* stream cell within ``max_m``
    is taken - never the cell with the largest accumulation, which would jump
    to the main channel instead of the small tributary.
    """
    result = {"x_snap": None, "y_snap": None, "snap_m": None, "snap_method": "",
              "acc_cells": None, "reason": ""}
    if manual is not None:
        manual_x, manual_y = float(manual[0]), float(manual[1])
        offset = _distance(raw_x, raw_y, manual_x, manual_y)
        result.update({
            "x_snap": manual_x, "y_snap": manual_y,
            "snap_m": offset,
            "snap_method": "manual", "acc_cells": manual_acc,
            "reason": (f"采用人工核定出口（偏移 {offset:.2f} m，"
                       f"该像元累积 {manual_acc} 像元）"),
        })
        return result

    best = None
    for candidate in candidates or ():
        distance = _distance(raw_x, raw_y, float(candidate["x"]), float(candidate["y"]))
        if distance > float(max_m) + 1e-9:
            continue
        key = (distance, int(candidate["row"]), int(candidate["col"]))
        if best is None or key < best[0]:
            best = (key, candidate, distance)
    if best is None:
        result["reason"] = f"{max_m} m 范围内没有河网像元"
        if nearest_accumulating:
            result["reason"] += (
                f"；最近的汇流像元距 {nearest_accumulating['distance_m']:.1f} m，"
                f"累积 {nearest_accumulating['acc']} 像元，阈值可能过粗")
        return result
    candidate = best[1]
    result.update({
        "x_snap": float(candidate["x"]), "y_snap": float(candidate["y"]),
        "snap_m": round(best[2], 3), "snap_method": "nearest_stream",
        "acc_cells": candidate.get("acc"),
        "reason": (f"吸附到最近的河网像元（偏移 {best[2]:.2f} m，"
                   f"该像元累积 {candidate.get('acc')} 像元）"),
    })
    return result


def _distance(x1, y1, x2, y2):
    return math.hypot(float(x2) - float(x1), float(y2) - float(y1))


def _number(value, digits=3):
    """Round for the output; ``None`` stays ``None`` (unknown is left empty)."""
    if value is None:
        return None
    return round(float(value), digits)


# --------------------------------------------------------------------- S00
class InventoryStage(Stage):
    """登记输入：路径、哈希、大小与 DEM 元数据。"""

    name = "S00_inventory"
    runtime = "backend"
    depends_on = ()
    stop_on_review = False
    outputs = ("inventory.json", "data_register.csv")

    def plan(self, ctx):
        return {
            "dem_inputs": [str(item) for item in (ctx.config.get("dem_inputs") or [])],
            "bridges_file": ctx.config.get("bridges_file"),
            "crs": ctx.config.get("crs"),
        }

    def input_files(self, ctx):
        # The DEM and the bridge table live outside the run directory, so
        # their digests go into the plan, which is part of the cache key.
        return []

    def run(self, ctx):
        dem_inputs = [str(item) for item in (ctx.config.get("dem_inputs") or [])]
        if not dem_inputs:
            raise ContractError("项目未提供 DEM 输入")
        runner = QgisRunner(ctx.env, ctx.dir)

        dem_records = []
        for index, path in enumerate(dem_inputs, 1):
            source = Path(path)
            if not source.is_file():
                raise ContractError(f"DEM 文件不存在：{path}")
            digest = sha256_file(source)
            info = runner.gdalinfo(source)
            dem_records.append({
                "item_id": f"DEM{index:02d}",
                "path": str(source),
                "sha256": digest["sha256"],
                "bytes": digest["bytes"],
                "hash_kind": digest["hash_kind"],
                "metadata": _dem_metadata(info),
            })

        configured = str(ctx.config.get("crs") or "").strip()
        if configured:
            target_crs = {"authid": configured, "source": "project", "wkt": ""}
        else:
            first = dem_records[0]["metadata"]
            if not first["crs"]:
                raise ContractError("DEM 没有坐标系，项目也未指定 crs，无法确定目标坐标系")
            target_crs = {"authid": first["crs"], "source": "dem", "wkt": first["crs_wkt"]}

        bridges_record = {"path": "", "sha256": "", "bytes": 0, "hash_kind": "",
                          "row_count": 0, "fields": []}
        bridges_file = ctx.config.get("bridges_file")
        if bridges_file:
            source = Path(bridges_file)
            if not source.is_file():
                raise ContractError(f"桥位表不存在：{bridges_file}")
            digest = sha256_file(source)
            rows = read_csv_rows(source)
            bridges_record = {
                "path": str(source), "sha256": digest["sha256"], "bytes": digest["bytes"],
                "hash_kind": digest["hash_kind"], "row_count": len(rows),
                "fields": list(rows[0].keys()) if rows else [],
            }

        inventory = {
            "schema_version": "1.0",
            "stage": "S00_inventory",
            "project_id": ctx.project_id,
            "target_crs": target_crs,
            "dem_inputs": dem_records,
            "bridges": bridges_record,
            "options": dict(ctx.config.get("options") or {}),
            "tool_versions": ctx.env.fingerprint(),
        }
        ctx.write_json("inventory.json", inventory)

        register = []
        for record in dem_records:
            meta = record["metadata"]
            register.append({
                "item_id": record["item_id"], "role": "dem", "path": record["path"],
                "sha256": record["sha256"], "bytes": record["bytes"],
                "hash_kind": record["hash_kind"], "format": "GeoTIFF",
                "crs": meta["crs"], "width": meta["width"], "height": meta["height"],
                "res_x_m": meta["res_x"], "res_y_m": meta["res_y"],
                "band_count": meta["bands"], "band_type": meta["band_type"],
                "nodata": meta["nodata"], "row_count": "", "status": "registered",
                "detail": meta["description"],
            })
        if bridges_record["path"]:
            register.append({
                "item_id": "BRG01", "role": "bridges", "path": bridges_record["path"],
                "sha256": bridges_record["sha256"], "bytes": bridges_record["bytes"],
                "hash_kind": bridges_record["hash_kind"], "format": "CSV", "crs": "",
                "width": "", "height": "", "res_x_m": "", "res_y_m": "",
                "band_count": "", "band_type": "", "nodata": "",
                "row_count": bridges_record["row_count"], "status": "registered",
                "detail": "；".join(bridges_record["fields"]),
            })
        write_csv_rows(ctx.path("data_register.csv"), register, INVENTORY_FIELDS)

    def verify(self, ctx):
        inventory = ctx.read_json("inventory.json")
        checks = []
        missing = [item["path"] for item in inventory["dem_inputs"]
                   if not Path(item["path"]).is_file()]
        checks.append(Check("dem_files_present", "pass" if not missing else "fail",
                            "DEM 文件齐全" if not missing else f"缺少 {missing}"))
        checks.append(Check("dem_hashes", "pass",
                            "；".join(f"{item['item_id']}={item['sha256'][:12]}"
                                      for item in inventory["dem_inputs"])))
        single = [item for item in inventory["dem_inputs"] if item["metadata"]["bands"] != 1]
        checks.append(Check("dem_single_band", "pass" if not single else "warn",
                            "DEM 均为单波段高程" if not single else f"多波段 DEM：{single}"))
        no_grid = [item["item_id"] for item in inventory["dem_inputs"]
                   if not item["metadata"]["crs"]]
        checks.append(Check("dem_crs_readable", "pass" if not no_grid else "fail",
                            "DEM 坐标系可读" if not no_grid else f"缺少坐标系：{no_grid}"))
        checks.append(Check("target_crs", "pass",
                            f"目标坐标系 {inventory['target_crs']['authid']}"
                            f"（来源：{inventory['target_crs']['source']}）"))
        register_rows = read_csv_rows(ctx.path("data_register.csv"))
        checks.append(Check("data_register", "pass" if register_rows else "fail",
                            f"登记 {len(register_rows)} 项"))
        return checks


def _crs_authid(coordinate):
    """CRS identifier of a ``gdalinfo -json`` coordinate system block.

    GDAL 3.13 no longer writes an ``id`` field; the authority code is then
    read from the WKT, where the last ``ID["EPSG",code]`` is the CRS itself.
    """
    identifier = str(coordinate.get("id") or "").strip()
    if identifier:
        return identifier
    wkt = str(coordinate.get("wkt") or "")
    matches = re.findall(r'ID\["([^"]+)"\s*,\s*"?(\d+)"?\]', wkt)
    if matches:
        authority, code = matches[-1]
        return f"{authority}:{code}"
    return ""


def _dem_metadata(info):
    """Pull the grid description out of the ``gdalinfo -json`` output."""
    size = info.get("size") or [0, 0]
    transform = info.get("geoTransform") or [0.0] * 6
    bands = info.get("bands") or []
    first = bands[0] if bands else {}
    coordinate = info.get("coordinateSystem") or {}
    return {
        "crs": _crs_authid(coordinate),
        "crs_wkt": coordinate.get("wkt") or "",
        "width": int(size[0]) if len(size) > 0 else 0,
        "height": int(size[1]) if len(size) > 1 else 0,
        "res_x": abs(float(transform[1])) if len(transform) > 1 else 0.0,
        "res_y": abs(float(transform[5])) if len(transform) > 5 else 0.0,
        "transform": [float(value) for value in transform],
        "bands": len(bands),
        "band_type": first.get("type") or "",
        "nodata": first.get("noDataValue"),
        "description": first.get("description") or "",
        "units": first.get("unit") or "",
    }


# --------------------------------------------------------------------- S01
class TerrainStage(Stage):
    """地形准备：实际地形与水文工作网格分开保存。"""

    name = "S01_terrain"
    runtime = "qgis"
    depends_on = ("S00_inventory",)
    stop_on_review = False
    outputs = ("dem_actual.tif", "dem_hydro.tif", "grid_manifest.json", "dem_stats.json",
               "hillshade.tif")

    def plan(self, ctx):
        inventory = ctx.upstream_json("S00_inventory", "inventory.json")
        options = ctx.config.get("options") or {}
        return {
            "target_crs": inventory["target_crs"]["authid"],
            "crs_source": inventory["target_crs"]["source"],
            "working_resolution_m": options.get("working_resolution_m"),
            "resampling": "Bilinear",
            "nodata": -9999.0,
            "dem_inputs": [item["path"] for item in inventory["dem_inputs"]],
            "dem_sha256": {item["path"]: item["sha256"] for item in inventory["dem_inputs"]},
            "hillshade": {"z_factor": 1.0, "azimuth": 315.0, "altitude": 45.0},
            "depression_filling": False,
            "stream_burning": False,
        }

    def input_files(self, ctx):
        return [ctx.upstream("S00_inventory", "inventory.json")]

    def run(self, ctx):
        inventory = ctx.upstream_json("S00_inventory", "inventory.json")
        options = ctx.config.get("options") or {}
        runner = QgisRunner(ctx.env, ctx.dir)
        runner.run_script("s01_terrain.py", {
            "dem_inputs": [item["path"] for item in inventory["dem_inputs"]],
            "source_dems": [{"path": item["path"], "sha256": item["sha256"]}
                            for item in inventory["dem_inputs"]],
            "target_crs": inventory["target_crs"]["authid"],
            "crs_source": inventory["target_crs"]["source"],
            "working_resolution_m": options.get("working_resolution_m"),
            "resampling": "Bilinear",
            "nodata": -9999.0,
            "hillshade": {"z_factor": 1.0, "azimuth": 315.0, "altitude": 45.0},
            "outputs": {
                "dem_actual": str(ctx.path("dem_actual.tif")),
                "dem_hydro": str(ctx.path("dem_hydro.tif")),
                "hillshade": str(ctx.path("hillshade.tif")),
                "grid_manifest": str(ctx.path("grid_manifest.json")),
                "dem_stats": str(ctx.path("dem_stats.json")),
            },
            "temp_dir": str(ctx.temp),
        })

    def verify(self, ctx):
        manifest = ctx.read_json("grid_manifest.json")
        stats = ctx.read_json("dem_stats.json")
        inventory = ctx.upstream_json("S00_inventory", "inventory.json")
        checks = []
        target = inventory["target_crs"]["authid"]
        actual = (manifest.get("crs") or {}).get("authid")
        checks.append(Check("target_crs", "pass" if actual == target else "fail",
                            f"工作网格坐标系 {actual}（目标 {target}）"))
        digest = sha256_file(ctx.path("dem_hydro.tif"))["sha256"]
        recorded = (manifest.get("dem_hydro") or {}).get("sha256")
        checks.append(Check("grid_manifest_hash", "pass" if digest == recorded else "fail",
                            f"dem_hydro 哈希 {digest[:12]}"))
        actual_digest = sha256_file(ctx.path("dem_actual.tif"))["sha256"]
        checks.append(Check("actual_and_hydro_separate", "pass",
                            f"实际地形 {actual_digest[:12]} / 水文地形 {digest[:12]}"))
        nodata = manifest.get("nodata")
        checks.append(Check("nodata_explicit", "pass" if nodata is not None else "fail",
                            f"NoData={nodata}"))
        unit = manifest.get("vertical_unit") or {}
        checks.append(Check("vertical_unit_recorded",
                            "pass" if unit else "fail",
                            f"垂直单位：{unit.get('unit_type') or '未标注'}，"
                            f"offset={unit.get('offset')}，scale={unit.get('scale')}"))
        checks.append(Check("no_depression_filling", "pass",
                            "未做填洼、未烧河；r.watershed 直接使用该 DEM"))
        valid = (stats.get("dem_hydro") or {}).get("valid_cells") or 0
        checks.append(Check("dem_usable", "pass" if valid else "fail",
                            f"水文地形有效像元 {valid}"))
        extent = manifest.get("extent") or {}
        outside = []
        for bridge in ctx.bridges():
            x, y = as_float(bridge.get("x")), as_float(bridge.get("y"))
            if x is None or y is None:
                continue
            if not (extent.get("xmin", 0) <= x <= extent.get("xmax", 0)
                    and extent.get("ymin", 0) <= y <= extent.get("ymax", 0)):
                outside.append(bridge.get("bridge_id"))
        checks.append(Check("bridges_inside_dem", "pass" if not outside else "warn",
                            "全部桥位在 DEM 范围内" if not outside else
                            f"桥位落在 DEM 之外：{outside}"))
        return checks


# --------------------------------------------------------------------- S02
class DrainageStage(Stage):
    """流向与汇流累积：整幅 DEM 只算一次，逐桥复用。"""

    name = "S02_drainage"
    runtime = "qgis"
    depends_on = ("S01_terrain",)
    stop_on_review = False
    outputs = ("flowdir_d8.tif", "flowacc_d8.tif", "stream.tif", "drainage_log.json")

    def plan(self, ctx):
        manifest = ctx.upstream_json("S01_terrain", "grid_manifest.json")
        options = ctx.config.get("options") or {}
        area_km2 = float(options.get("stream_threshold_km2") or 0.02)
        cells = threshold_cells(area_km2, manifest["resolution_x"], manifest["resolution_y"])
        return {
            "watershed_algorithm": "grass:r.watershed",
            "stream_algorithm": "grass:r.watershed (stream output of the same run)",
            "single_flow_direction": True,
            "positive_accumulation": True,
            "threshold_km2": area_km2,
            "threshold_cells": cells,
            "cell_size": [manifest["resolution_x"], manifest["resolution_y"]],
            "grid_id": manifest["grid_id"],
            "memory_mb": 300,
        }

    def input_files(self, ctx):
        return [ctx.upstream("S01_terrain", "dem_hydro.tif"),
                ctx.upstream("S01_terrain", "grid_manifest.json")]

    def run(self, ctx):
        manifest = ctx.upstream_json("S01_terrain", "grid_manifest.json")
        options = ctx.config.get("options") or {}
        area_km2 = float(options.get("stream_threshold_km2") or 0.02)
        cells = threshold_cells(area_km2, manifest["resolution_x"], manifest["resolution_y"])
        runner = QgisRunner(ctx.env, ctx.dir)
        help_watershed = runner.algorithm_help("grass:r.watershed")
        runner.run_script("s02_drainage.py", {
            "elevation": str(ctx.upstream("S01_terrain", "dem_hydro.tif")),
            "threshold_km2": area_km2,
            "threshold_cells": cells,
            "memory_mb": 300,
            "cellsize": 0,
            "outputs": {
                "flowdir": str(ctx.path("flowdir_d8.tif")),
                "flowacc": str(ctx.path("flowacc_d8.tif")),
                "stream": str(ctx.path("stream.tif")),
                "drainage_log": str(ctx.path("drainage_log.json")),
            },
            "temp_dir": str(ctx.temp),
        })
        log = ctx.read_json("drainage_log.json")
        log["algorithm_help"] = {"grass:r.watershed": help_watershed}
        ctx.write_json("drainage_log.json", log)

    def verify(self, ctx):
        log = ctx.read_json("drainage_log.json")
        stats = log.get("statistics") or {}
        checks = []
        invalid = stats.get("invalid_cells") or 0
        checks.append(Check("flowdir_encoding", "pass" if not invalid else "fail",
                            "流向编码为 GRASS 1-8" if not invalid else
                            f"有 {invalid} 个非法编码"))
        manifest = ctx.upstream_json("S01_terrain", "grid_manifest.json")
        region = log.get("region") or {}
        same = (region.get("width") == manifest["width"]
                and region.get("height") == manifest["height"]
                and abs(region.get("cellsize_x", 0) - manifest["resolution_x"]) < 1e-6)
        checks.append(Check("grid_consistent", "pass" if same else "fail",
                            f"流域与 DEM 同网格：{region.get('width')}×{region.get('height')} "
                            f"@{region.get('cellsize_x')} m"))
        negative_dir = stats.get("flowdir_negative_cells") or 0
        negative_acc = stats.get("flowacc_negative_cells") or 0
        if negative_dir or negative_acc:
            detail = (f"负值像元：流向 {negative_dir}、累积 {negative_acc}；"
                      "GRASS 用负号标记累积可能被低估的像元（多为分析域边界），"
                      "方向由绝对值给出")
            checks.append(Check("accumulation_negative", "warn", detail))
        else:
            checks.append(Check("accumulation_negative", "pass", "累积与流向均为非负"))
        stream_cells = stats.get("stream_cells") or 0
        checks.append(Check("stream_network", "pass" if stream_cells else "fail",
                            f"河网像元 {stream_cells}（阈值 {log['threshold']['cells']} 像元 "
                            f"= {log['threshold']['area_km2']} km²）"))
        algorithms = log.get("algorithms") or {}
        same_source = (algorithms.get("drainage", {}).get("id") == "grass:r.watershed"
                       and algorithms.get("stream", {}).get("id", "").startswith("grass:r.watershed")
                       and log.get("outputs", {}).get("flowacc_d8") == outputs_path(ctx, "flowacc_d8.tif"))
        checks.append(Check("single_source", "pass" if same_source else "fail",
                            "流向、累积、河网同源于一次 r.watershed 运行"))
        checks.append(Check("computed_once", "pass",
                            "整幅 DEM 只计算一次，逐桥复用"))
        return checks


def outputs_path(ctx, name):
    return str(ctx.path(name))


# --------------------------------------------------------------------- S03
class OutletsStage(Stage):
    """出口核定：人工核定优先，否则吸附到最近的河网像元。"""

    name = "S03_outlets"
    runtime = "qgis"
    depends_on = ("S02_drainage",)
    stop_on_review = True
    outputs = ("outlets.csv",)

    def plan(self, ctx):
        options = ctx.config.get("options") or {}
        log = ctx.upstream_json("S02_drainage", "drainage_log.json")
        return {
            "snap_max_m": float(options.get("outlet_snap_max_m") or 50),
            "stream_source": "grass:r.watershed stream output",
            "threshold_cells": log.get("threshold", {}).get("cells"),
            "grid_id": log.get("grid_id"),
        }

    def input_files(self, ctx):
        return [ctx.upstream("S02_drainage", "stream.tif"),
                ctx.upstream("S02_drainage", "flowacc_d8.tif"),
                ctx.upstream("S02_drainage", "drainage_log.json")]

    def run(self, ctx):
        manifest = ctx.upstream_json("S01_terrain", "grid_manifest.json")
        options = ctx.config.get("options") or {}
        snap_max = float(options.get("outlet_snap_max_m") or 50)
        cell_area = manifest["cell_area_m2"]
        bridges = ctx.bridges()
        runner = QgisRunner(ctx.env, ctx.dir)
        result = runner.run_script("s03_outlets.py", {
            "stream": str(ctx.upstream("S02_drainage", "stream.tif")),
            "flowacc": str(ctx.upstream("S02_drainage", "flowacc_d8.tif")),
            "dem_hydro": str(ctx.upstream("S01_terrain", "dem_hydro.tif")),
            "snap_max_m": snap_max,
            "bridges": [{"bridge_id": row["bridge_id"], "x": as_float(row.get("x")),
                         "y": as_float(row.get("y")),
                         "x_snap": as_float(row.get("x_snap")),
                         "y_snap": as_float(row.get("y_snap"))} for row in bridges],
        })
        facts = {item["bridge_id"]: item for item in result.data.get("bridges", [])}

        rows = []
        for bridge in bridges:
            fact = facts.get(bridge["bridge_id"], {})
            manual = None
            manual_acc = None
            if as_float(bridge.get("x_snap")) is not None and as_float(bridge.get("y_snap")) is not None:
                manual = (as_float(bridge.get("x_snap")), as_float(bridge.get("y_snap")))
                manual_acc = fact.get("acc_at_manual")
            decision = select_outlet(
                as_float(bridge.get("x")), as_float(bridge.get("y")),
                fact.get("candidates", []), snap_max, manual=manual, manual_acc=manual_acc,
                nearest_accumulating=fact.get("nearest_accumulating"))
            acc = decision["acc_cells"]
            area = None
            if acc is not None:
                area = round(abs(float(acc)) * cell_area / 1e6, 6)
            rows.append({
                "bridge_id": bridge["bridge_id"],
                "hms_name": bridge.get("hms_name") or "",
                "x_raw": as_float(bridge.get("x")),
                "y_raw": as_float(bridge.get("y")),
                "x_snap": decision["x_snap"],
                "y_snap": decision["y_snap"],
                "snap_m": decision["snap_m"],
                "snap_method": decision["snap_method"],
                "acc_cells": acc,
                "area_est_km2": area,
                "review_status": bridge.get("review_status") or "pending",
                "reason": decision["reason"],
            })
        write_csv_rows(ctx.path("outlets.csv"), rows, OUTLET_FIELDS)

    def verify(self, ctx):
        rows = read_csv_rows(ctx.path("outlets.csv"))
        active = {row["bridge_id"] for row in ctx.active_bridges()}
        checks = []
        unresolved = [row["bridge_id"] for row in rows
                      if row["bridge_id"] in active and not row.get("x_snap")]
        checks.append(Check("outlet_resolved", "pass" if not unresolved else "fail",
                            "每座桥都有出口" if not unresolved else f"未确定出口：{unresolved}"))
        duplicated = [row["bridge_id"] for row in rows
                      if sum(1 for other in rows if other["bridge_id"] == row["bridge_id"]) > 1]
        checks.append(Check("unique_bridge_id", "pass" if not duplicated else "fail",
                            "桥位 ID 唯一" if not duplicated else f"重复：{duplicated}"))
        offsets = [row["bridge_id"] for row in rows if row.get("snap_m") is None]
        checks.append(Check("offset_recorded", "pass" if not offsets else "warn",
                            "吸附偏移已记录" if not offsets else f"缺少偏移：{offsets}"))
        methods = sorted({row.get("snap_method") for row in rows if row.get("snap_method")})
        checks.append(Check("snap_method", "pass", f"吸附方法：{methods or '无'}"))
        detail = "；".join(f"{row['bridge_id']}: {row.get('snap_method') or '未确定'} "
                           f"偏移 {row.get('snap_m') or '—'} m"
                           f"（累积 {row.get('acc_cells') or '—'} 像元）"
                           for row in rows if row["bridge_id"] in active)
        checks.append(Check(
            "outlet_role_review", "needs_review",
            "自动吸附只是候选提案，出口是否代表目标沟道必须人工核定："
            "计算点应放在正确沟道的高累积像元（手册 B:533），"
            "并核对同一沟内上下游连通、记录是否位于汇流口上/下游（手册 B:534）；"
            "50 m 只是寻找河网的尝试范围而不是合格标准，"
            "跨到主河即使只有几米也可能严重错误（手册 B:537）。"
            + ("候选：" + detail if detail else "无活动桥位")))
        return checks


# --------------------------------------------------------------------- S04
class BasinsStage(Stage):
    """逐桥流域：逐点循环、只取流域值、dissolve、允许多部件。"""

    name = "S04_basins"
    runtime = "qgis"
    depends_on = ("S03_outlets",)
    stop_on_review = False
    outputs = ("basins.gpkg", "basins.geojson", "subbasin_hms.shp", "subbasin_hms.shx",
               "subbasin_hms.dbf", "subbasin_hms.prj", "basin_stats.json")

    def plan(self, ctx):
        return {
            "outlet_algorithm": "grass:r.water.outlet",
            "polygonize_algorithm": "gdal:polygonize",
            "extract_algorithm": "native:extractbyexpression",
            "dissolve_algorithm": "native:dissolve",
            "basin_value": 1,
            "one_outlet_per_call": True,
            "keep_all_parts": True,
        }

    def input_files(self, ctx):
        return [ctx.upstream("S02_drainage", "flowdir_d8.tif"),
                ctx.upstream("S03_outlets", "outlets.csv")]

    def run(self, ctx):
        manifest = ctx.upstream_json("S01_terrain", "grid_manifest.json")
        outlets = read_csv_rows(ctx.upstream("S03_outlets", "outlets.csv"))
        active = {row["bridge_id"] for row in ctx.active_bridges()}
        selected = []
        for row in outlets:
            if row["bridge_id"] not in active:
                continue
            x_snap, y_snap = as_float(row.get("x_snap")), as_float(row.get("y_snap"))
            if x_snap is None or y_snap is None:
                raise ContractError(f"桥位 {row['bridge_id']} 没有确定出口，无法划分流域")
            selected.append({
                "bridge_id": row["bridge_id"], "hms_name": row.get("hms_name") or "",
                "x_snap": x_snap, "y_snap": y_snap, "snap_m": as_float(row.get("snap_m")),
            })
        if not selected:
            raise ContractError("没有活动桥位，无法划分流域")

        runner = QgisRunner(ctx.env, ctx.dir)
        result = runner.run_script("s04_basins.py", {
            "flowdir": str(ctx.upstream("S02_drainage", "flowdir_d8.tif")),
            "dem_hydro": str(ctx.upstream("S01_terrain", "dem_hydro.tif")),
            "target_crs": manifest["crs"]["authid"],
            "bridges": selected,
            "outputs": {
                "basins_gpkg": str(ctx.path("basins.gpkg")),
                "basins_geojson": str(ctx.path("basins.geojson")),
                "subbasin_shp": str(ctx.path("subbasin_hms.shp")),
            },
            "temp_dir": str(ctx.temp),
        })
        basins = result.data.get("basins", [])
        stats = {
            "schema_version": "1.0",
            "stage": "S04_basins",
            "crs": result.data.get("crs", {}),
            "cell_area_m2": result.data.get("cell_area_m2"),
            "products": result.data.get("products", {}),
            "basins": basins,
            "overlaps": result.data.get("overlaps", []),
            "overlap_total_m2": result.data.get("overlap_total_m2", 0.0),
            "tool_versions": ctx.env.fingerprint(),
        }
        ctx.write_json("basin_stats.json", stats)

    def verify(self, ctx):
        stats = ctx.read_json("basin_stats.json")
        basins = stats.get("basins") or []
        checks = []
        empty = [item["bridge_id"] for item in basins
                 if not item.get("area_geometry_km2")]
        checks.append(Check("basin_not_empty", "pass" if not empty else "fail",
                            f"{len(basins)} 个流域" if not empty else f"空流域：{empty}"))
        deviations = []
        for item in basins:
            difference = item.get("area_difference_pct")
            if difference is None or abs(difference) > AREA_TOLERANCE_PCT:
                deviations.append(f"{item['bridge_id']}: {difference}%")
        checks.append(Check("area_cell_vector_consistent",
                            "pass" if not deviations else "warn",
                            "矢量面积与像元面积一致" if not deviations else
                            f"面积差异超过 {AREA_TOLERANCE_PCT}%：{deviations}"))
        edge = [item["bridge_id"] for item in basins if item.get("touches_dem_edge")]
        checks.append(Check("basin_edge", "pass" if not edge else "warn",
                            "流域未触及 DEM 边缘" if not edge else
                            f"流域触及 DEM 边缘：{edge}"))
        multi = [f"{item['bridge_id']}({item['parts']})" for item in basins
                 if (item.get("parts") or 1) > 1]
        checks.append(Check("multipart_recorded", "pass",
                            "所有部件均已保留" + (f"；多部件流域：{multi}" if multi else "")))
        companions = ["subbasin_hms.shx", "subbasin_hms.dbf", "subbasin_hms.prj"]
        missing = [name for name in companions if not ctx.path(name).is_file()]
        checks.append(Check("shapefile_companions", "pass" if not missing else "fail",
                            "SHP 配套文件齐全" if not missing else f"缺少 {missing}"))
        crs = (stats.get("crs") or {}).get("authid")
        checks.append(Check("crs_recorded", "pass" if crs else "fail",
                            f"basins.geojson 与 basins.gpkg 使用 {crs}"))

        # The two manuals disagree about the archived basins (A:582 "互不重叠"
        # against B:576 "仍需叠加核查"), so the overlap is measured. A nested
        # basin would double count the runoff when both are modelled as
        # independent subbasins in HMS - that is a decision for the reviewer,
        # not a reason to fail the stage.
        overlaps = stats.get("overlaps") or []
        if overlaps:
            pairs = "；".join(
                f"{item.get('a')}∩{item.get('b')}: "
                f"{float(item.get('overlap_m2') or 0.0):.1f} m²"
                f"（占较小流域 {item.get('pct_of_smaller')}%）"
                for item in overlaps)
            checks.append(Check(
                "basins_non_overlapping", "needs_review",
                f"流域存在重叠，需人工核定：{pairs}。"
                "嵌套流域在 HMS 中按独立子流域建模会重复计流量，"
                "需人工决定是否改用 Reach/Junction 拓扑（手册 A:582 / B:576 / B:101）"))
        else:
            checks.append(Check("basins_non_overlapping", "pass",
                                "逐对叠加核查：各流域互不重叠"))
        return checks


# --------------------------------------------------------------------- S05
class CharacteristicsStage(Stage):
    """地形特征：最长流路、面积双口径、两种坡度。"""

    name = "S05_characteristics"
    runtime = "qgis"
    depends_on = ("S04_basins",)
    stop_on_review = False
    outputs = ("gis_parameters.csv", "longest_path.gpkg", "longest_path.geojson")

    def plan(self, ctx):
        manifest = ctx.upstream_json("S01_terrain", "grid_manifest.json")
        return {
            "slope_algorithm": "gdal:slope",
            "slope_as_percent": True,
            "area_basis": "planar",
            "ellipsoid": "WGS84",
            "path_method": "d8_dynamic_program",
            "grid_id": manifest["grid_id"],
            "cell_size": [manifest["resolution_x"], manifest["resolution_y"]],
        }

    def input_files(self, ctx):
        return [ctx.upstream("S01_terrain", "dem_hydro.tif"),
                ctx.upstream("S02_drainage", "flowdir_d8.tif"),
                ctx.upstream("S02_drainage", "flowacc_d8.tif"),
                ctx.upstream("S03_outlets", "outlets.csv"),
                ctx.upstream("S04_basins", "basin_stats.json")]

    def run(self, ctx):
        manifest = ctx.upstream_json("S01_terrain", "grid_manifest.json")
        # basin_stats.json is a product of S04_basins; the stage directory of
        # S05 does not contain it.
        stats = ctx.upstream_json("S04_basins", "basin_stats.json")
        outlets = read_csv_rows(ctx.upstream("S03_outlets", "outlets.csv"))
        active = {row["bridge_id"] for row in ctx.active_bridges()}
        selected = []
        for row in outlets:
            if row["bridge_id"] not in active:
                continue
            x_snap, y_snap = as_float(row.get("x_snap")), as_float(row.get("y_snap"))
            if x_snap is None or y_snap is None:
                raise ContractError(f"桥位 {row['bridge_id']} 没有确定出口，无法追踪流路")
            selected.append({
                "bridge_id": row["bridge_id"], "hms_name": row.get("hms_name") or "",
                "x_snap": x_snap, "y_snap": y_snap,
            })
        runner = QgisRunner(ctx.env, ctx.dir)
        result = runner.run_script("s05_characteristics.py", {
            "dem_hydro": str(ctx.upstream("S01_terrain", "dem_hydro.tif")),
            "flowdir": str(ctx.upstream("S02_drainage", "flowdir_d8.tif")),
            "flowacc": str(ctx.upstream("S02_drainage", "flowacc_d8.tif")),
            "target_crs": manifest["crs"]["authid"],
            "grid_id": manifest["grid_id"],
            "stage": "S05_characteristics",
            "bridges": selected,
            "basin_stats": stats.get("basins", []),
            "outputs": {
                "longest_path_gpkg": str(ctx.path("longest_path.gpkg")),
                "longest_path_geojson": str(ctx.path("longest_path.geojson")),
            },
            "temp_dir": str(ctx.temp),
        })

        basins = {item["bridge_id"]: item for item in stats.get("basins", [])}
        rows = []
        for item in result.data.get("rows", []):
            basin = basins.get(item["bridge_id"], {})
            rows.append({
                "bridge_id": item["bridge_id"],
                "hms_name": item.get("hms_name") or "",
                "area_geometry_km2": basin.get("area_geometry_km2"),
                "area_ellipsoid_km2": basin.get("area_ellipsoid_km2"),
                "area_basis": "planar",
                "longest_path_m": item.get("longest_path_m"),
                "path_status": item.get("path_status"),
                "z_up_m": item.get("z_up_m"),
                "z_out_m": item.get("z_out_m"),
                "path_slope_m_m": item.get("path_slope_m_m"),
                "slope_10_85_m_m": item.get("slope_10_85_m_m"),
                "basin_slope_pct": item.get("basin_slope_pct"),
                "z_min_m": item.get("z_min_m"),
                "z_mean_m": item.get("z_mean_m"),
                "z_max_m": item.get("z_max_m"),
                "grid_id": manifest["grid_id"],
            })
        write_csv_rows(ctx.path("gis_parameters.csv"), rows, GIS_PARAMETER_FIELDS)
        ctx.write_json("gis_characteristics_detail.json",
                       {"rows": result.data.get("rows", []),
                        "products": result.data.get("products", {}),
                        "cell_area_m2": result.data.get("cell_area_m2")})

    def verify(self, ctx):
        rows = read_csv_rows(ctx.path("gis_parameters.csv"))
        detail = ctx.read_json("gis_characteristics_detail.json")
        details = {item["bridge_id"]: item for item in detail.get("rows", [])}
        checks = []
        failed = [row["bridge_id"] for row in rows if row.get("path_status") == "failed"]
        suspicious = [row["bridge_id"] for row in rows if row.get("path_status") == "suspicious"]
        if failed:
            status = "fail"
            detail = f"流路异常：{failed}"
        elif suspicious:
            reasons = "；".join(
                f"{row['bridge_id']}: {details.get(row['bridge_id'], {}).get('path_reason') or '待核查'}"
                for row in rows if row["bridge_id"] in suspicious)
            status = "warn"
            detail = f"流路存在待核查项：{suspicious}（{reasons}）"
        else:
            status = "pass"
            detail = "所有流路状态正常"
        checks.append(Check("path_status", status, detail))
        mismatch = [f"{row['bridge_id']}: {details[row['bridge_id']].get('direction_mismatches')}"
                    for row in rows
                    if details.get(row["bridge_id"], {}).get("direction_mismatches")]
        checks.append(Check("path_follows_drainage", "pass" if not mismatch else "fail",
                            "路径每一步与流向栅格一致" if not mismatch else
                            f"流向不一致：{mismatch}"))
        bad_grade = [row["bridge_id"] for row in rows
                     if as_float(row.get("z_up_m")) is not None
                     and as_float(row.get("z_out_m")) is not None
                     and as_float(row.get("z_up_m")) <= as_float(row.get("z_out_m"))]
        checks.append(Check("zup_above_zout", "pass" if not bad_grade else "fail",
                            "Zup 大于 Zout" if not bad_grade else f"高程关系错误：{bad_grade}"))
        mismatched = []
        for row in rows:
            item = details.get(row["bridge_id"], {})
            cells_area = item.get("area_from_cells_km2")
            vector_area = as_float(row.get("area_geometry_km2"))
            if cells_area and vector_area:
                deviation = abs(vector_area - cells_area) / cells_area * 100
                if deviation > AREA_TOLERANCE_PCT:
                    mismatched.append(f"{row['bridge_id']}: {deviation:.2f}%")
        checks.append(Check("path_area_consistency", "pass" if not mismatched else "warn",
                            "路径所在集与流域面积自洽" if not mismatched else
                            f"面积不自洽：{mismatched}"))
        blanks = [row["bridge_id"] for row in rows
                  if not row.get("longest_path_m") or not row.get("z_up_m")
                  or not row.get("basin_slope_pct")]
        checks.append(Check("parameters_filled", "pass" if not blanks else "warn",
                            "参数齐全" if not blanks else f"缺少参数：{blanks}"))
        checks.append(Check("slope_units", "pass",
                            "path_slope_m_m 为路径纵坡（m/m），basin_slope_pct 为全流域平均坡度（%）"))
        return checks


def stages():
    """The GIS stages in pipeline order."""
    return [InventoryStage(), TerrainStage(), DrainageStage(), OutletsStage(),
            BasinsStage(), CharacteristicsStage()]
