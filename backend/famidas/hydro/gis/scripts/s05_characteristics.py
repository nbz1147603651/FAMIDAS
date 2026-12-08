"""S05 地形特征: longest flow path, areas, slopes and basin statistics.

Runs inside the QGIS Python runtime.

This machine has no ``grass:r.accumulate``, so the longest flow path is
traced with the module's own dynamic program over the *same* D8 drainage
raster that S02 produced (see ``docs/hydro-module-design.md`` section 5.1).
The result is cross-checked against the flow accumulation and against the
basin polygon of S04; a mismatch is reported instead of being smoothed over.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402
import d8path  # noqa: E402

PATH_FIELDS = [
    ("bridge_id", "str"), ("hms_name", "str"), ("length_m", "double"),
    ("z_up_m", "double"), ("z_out_m", "double"), ("path_slope", "double"),
    ("slope_1085", "double"), ("cells", "int"), ("path_status", "str"),
]

#: How many cells the boundary effect may explain beyond the number of the
#: boundary cells of the tree.
BOUNDARY_TOLERANCE_CELLS = 2


def path_profile(points, elevations):
    """Cumulative distance from the outlet and the interpolated elevations."""
    import numpy as np
    distances = [0.0]
    for first, second in zip(points, points[1:]):
        distances.append(distances[-1] + ((second[0] - first[0]) ** 2
                                           + (second[1] - first[1]) ** 2) ** 0.5)
    return np.array(distances), np.array(elevations)


def slope_between(distances, elevations, lower, upper):
    """Slope (m/m) between two elevation levels of the path."""
    import numpy as np
    z_low = elevations[0] + lower * (elevations[-1] - elevations[0])
    z_high = elevations[0] + upper * (elevations[-1] - elevations[0])
    if elevations[-1] < elevations[0]:
        z_low, z_high = z_high, z_low
    s_low = float(np.interp(z_low, elevations, distances))
    s_high = float(np.interp(z_high, elevations, distances))
    if abs(s_high - s_low) < 1e-9:
        return None
    return (z_high - z_low) / (s_high - s_low)


def main():
    params = common.load_params()
    common.start_qgis()
    import numpy as np
    from qgis.core import QgsGeometry

    outputs = params["outputs"]
    temp_dir = Path(params["temp_dir"])
    temp_dir.mkdir(parents=True, exist_ok=True)
    crs_authid = params["target_crs"]

    grid = common.raster_meta(params["dem_hydro"])
    gt = grid["geotransform"]
    width, height = grid["width"], grid["height"]
    dx, dy = abs(gt[1]), abs(gt[5])
    cell_area = dx * dy

    flowdir = common.band_array(params["flowdir"])
    flowacc = common.band_array(params["flowacc"]).astype("float64")
    dem_valid, dem_values = common.nodata_mask(params["dem_hydro"])

    # --- slope of the whole DEM, in percent (one raster for all bridges) --
    slope_path = temp_dir / f"{params.get('stage', 'S05')}_slope_pct.tif"
    common.run_algorithm("gdal:slope", {
        "INPUT": params["dem_hydro"],
        "BAND": 1,
        "SCALE": 1.0,
        "AS_PERCENT": True,
        "COMPUTE_EDGES": False,
        "ZEVENBERGEN": False,
        "OPTIONS": "",
        "CREATION_OPTIONS": "",
        "EXTRA": "",
        "OUTPUT": str(slope_path),
    })
    slope_valid, slope_values = common.nodata_mask(slope_path)

    downstream = d8path.downstream_index(flowdir, valid=dem_valid)

    vector_areas = {item["bridge_id"]: item for item in params.get("basin_stats", [])}
    rows = []
    path_features = []
    for bridge in params["bridges"]:
        bridge_id = bridge["bridge_id"]
        hms_name = bridge.get("hms_name") or ""
        outlet_cell = common.cell_index(gt, width, height,
                                        float(bridge["x_snap"]), float(bridge["y_snap"]))
        row = {
            "bridge_id": bridge_id, "hms_name": hms_name,
            "longest_path_m": None, "path_status": "failed",
            "z_up_m": None, "z_out_m": None, "path_slope_m_m": None,
            "slope_10_85_m_m": None, "basin_slope_pct": None,
            "z_min_m": None, "z_mean_m": None, "z_max_m": None,
        }
        if outlet_cell is None:
            row["path_reason"] = "出口落在 DEM 之外"
            rows.append(row)
            continue
        outlet_row, outlet_col = outlet_cell
        outlet_index = outlet_row * width + outlet_col

        result = d8path.longest_path(flowdir, downstream, outlet_index, dx, dy)
        connected, depth, levels = d8path.connected_upstream(downstream, outlet_index)
        mask = connected.reshape(height, width)

        ok, mismatches = d8path.path_directions(flowdir, result["path"], dx, dy)
        if not result["path"]:
            row["path_reason"] = "D8 树上找不到通向出口的路径"
            rows.append(row)
            continue

        path_cells = result["path"]
        upstream_index = path_cells[0]
        up_row, up_col = divmod(upstream_index, width)

        z_up = float(dem_values[up_row, up_col])
        z_out = float(dem_values[outlet_row, outlet_col])
        length = float(result["length_m"])

        points = []
        elevations = []
        for cell in reversed(path_cells):
            cell_row, cell_col = divmod(cell, width)
            points.append(common.pixel_center(gt, cell_row, cell_col))
            elevations.append(float(dem_values[cell_row, cell_col]))
        distances, elevation_array = path_profile(points, elevations)

        notes = []
        faults = []
        if not ok:
            faults.append(f"路径上有 {len(mismatches)} 步与流向栅格不一致")
        if not (z_up > z_out):
            faults.append(f"Zup({z_up:.2f}) 不大于 Zout({z_out:.2f})")

        acc_at_outlet = abs(float(flowacc[outlet_row, outlet_col]))
        acc_at_source = abs(float(flowacc[up_row, up_col]))
        # GRASS r.watershed does not propagate the contribution of the
        # outermost cells of the DEM: their slope is broken at the edge of the
        # analysis domain, so their runoff never reaches the interior and is
        # not part of the accumulation. The D8 tree of the drainage raster
        # still holds those cells, so the two numbers differ by exactly the
        # number of boundary cells of the tree. That is a known boundary
        # effect and not a different flow direction (manual B:445).
        boundary = np.zeros((height, width), dtype=bool)
        boundary[0, :] = True
        boundary[-1, :] = True
        boundary[:, 0] = True
        boundary[:, -1] = True
        boundary_cells = int((mask & boundary).sum())
        acc_deficit = result["connected_cells"] - acc_at_outlet
        outlet_flowdir_sign = int(np.sign(float(flowdir[outlet_row, outlet_col])))
        row["boundary_cells"] = boundary_cells
        row["acc_deficit"] = acc_deficit
        row["outlet_flowdir_sign"] = outlet_flowdir_sign

        explained = (acc_deficit > 0 and boundary_cells > 0
                     and acc_deficit <= boundary_cells + BOUNDARY_TOLERANCE_CELLS)
        if explained:
            notes.append(
                f"GRASS r.watershed 累积不传播 DEM 最外圈像元"
                f"（实测边界像元 {boundary_cells} 个），出口累积 {acc_at_outlet:.0f} "
                f"与 D8 树 {result['connected_cells']} 相差 {acc_deficit:.0f} "
                f"属已知边界低估，非流向不一致")
        elif acc_deficit != 0:
            faults.append(
                f"出口累积像元数 {acc_at_outlet:.0f} 与 D8 树上像元数 "
                f"{result['connected_cells']} 不一致（差 {acc_deficit:.0f}，"
                f"边界像元 {boundary_cells}，无法由边界效应解释）")
        if outlet_flowdir_sign < 0:
            notes.append("GRASS 已用负流向标记该出口累积可能低估")
        if acc_at_source > 1.5:
            faults.append(f"路径起点不是源点（累积 {acc_at_source:.0f}）")

        vector = vector_areas.get(bridge_id)
        area_from_vector = None
        if vector:
            area_from_vector = vector.get("area_geometry_km2")
        cells_area_km2 = result["connected_cells"] * cell_area / 1e6
        if area_from_vector and cells_area_km2:
            deviation = abs(area_from_vector - cells_area_km2) / cells_area_km2 * 100
            if deviation > 2.0:
                notes.append(f"矢量面积与像元面积相差 {deviation:.2f}%")

        basin_mask = mask & dem_valid
        if basin_mask.any():
            basin_dem = dem_values[basin_mask]
            row["z_min_m"] = float(basin_dem.min())
            row["z_mean_m"] = float(basin_dem.mean())
            row["z_max_m"] = float(basin_dem.max())
            slope_mask = basin_mask & slope_valid
            if slope_mask.any():
                row["basin_slope_pct"] = float(slope_values[slope_mask].mean())

        row["longest_path_m"] = round(length, 3)
        row["z_up_m"] = round(z_up, 3)
        row["z_out_m"] = round(z_out, 3)
        if length > 0:
            row["path_slope_m_m"] = round((z_up - z_out) / length, 6)
        slope_1085 = slope_between(distances, elevation_array, 0.10, 0.85)
        row["slope_10_85_m_m"] = round(slope_1085, 6) if slope_1085 is not None else None
        row["path_cells"] = len(path_cells)
        row["area_from_cells_km2"] = round(cells_area_km2, 6)
        row["acc_cells_at_outlet"] = acc_at_outlet
        row["connected_cells"] = result["connected_cells"]
        row["direction_mismatches"] = len(mismatches)
        row["path_reason"] = "；".join(notes + faults)

        # A path that does not follow the drainage, whose elevations are
        # inconsistent or that does not start at a source is broken. A
        # deviation that the boundary effect explains is a note that has to be
        # looked at, but it does not invalidate the path.
        if faults:
            row["path_status"] = "failed"
        elif notes:
            row["path_status"] = "suspicious"
        else:
            row["path_status"] = "ok"

        # The path is a multi line string; building it from WKT keeps the
        # geometry ownership inside QGIS.
        line = ", ".join(f"{first[0]} {first[1]}" for first in points)
        geometry = QgsGeometry.fromWkt(f"MULTILINESTRING(({line}))")
        if geometry.isNull():
            raise RuntimeError(f"{bridge_id}: 最长流路几何无法构造")
        path_features.append((geometry.asWkt(), {
            "bridge_id": bridge_id, "hms_name": hms_name,
            "length_m": round(length, 3), "z_up_m": round(z_up, 3),
            "z_out_m": round(z_out, 3),
            "path_slope": row["path_slope_m_m"], "slope_1085": row["slope_10_85_m_m"],
            "cells": len(path_cells), "path_status": row["path_status"],
        }))
        rows.append(row)

    gpkg = common.write_vector(outputs["longest_path_gpkg"], "longest_path", crs_authid,
                               PATH_FIELDS, path_features, driver="GPKG",
                               geometry_type="MultiLineString")
    geojson = common.write_vector(outputs["longest_path_geojson"], "longest_path",
                                  crs_authid, PATH_FIELDS, path_features,
                                  driver="GeoJSON", layer_options=["RFC7946=NO"],
                                  geometry_type="MultiLineString")

    common.finish(params, {
        "rows": rows,
        "products": {"longest_path_gpkg": gpkg, "longest_path_geojson": geojson},
        "cell_area_m2": cell_area,
        "crs": {"authid": crs_authid},
    })


if __name__ == "__main__":
    main()
