"""S01 地形准备: actual terrain, hydrologic working grid, hillshade, manifests.

Runs inside the QGIS Python runtime. The parameter file carries the DEM
paths, the target CRS and the output locations; the result file carries the
grid description and the raster statistics.

The actual terrain and the hydrologic terrain are stored in two separate
files. Nothing is filled in: no depression filling, no stream burning. The
only raster operation is a reprojection/resampling onto the working grid.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402


def raster_statistics(path):
    """Min/max/mean/stddev and the nodata share of one raster."""
    import numpy as np
    valid, values = common.nodata_mask(path)
    if not valid.any():
        return {"valid_cells": 0, "nodata_cells": int(valid.size),
                "min": None, "max": None, "mean": None, "stddev": None}
    data = values[valid]
    return {
        "valid_cells": int(valid.sum()),
        "nodata_cells": int(valid.size - valid.sum()),
        "min": float(data.min()),
        "max": float(data.max()),
        "mean": float(data.mean()),
        "stddev": float(data.std()),
    }


def main():
    params = common.load_params()
    common.start_qgis()
    from pathlib import Path

    outputs = params["outputs"]
    temp_dir = Path(params["temp_dir"])
    temp_dir.mkdir(parents=True, exist_ok=True)
    nodata = float(params.get("nodata", -9999.0))
    target_crs = params["target_crs"]
    dem_inputs = [str(item) for item in params["dem_inputs"]]

    resampling = common.enum_value("gdal:warpreproject", "RESAMPLING",
                                   params.get("resampling", "Bilinear"))
    data_type = common.enum_value("gdal:warpreproject", "DATA_TYPE", "Float32")

    # --- one source raster ------------------------------------------------
    source = dem_inputs[0]
    if len(dem_inputs) > 1:
        merged = temp_dir / "dem_merged.tif"
        common.run_algorithm("gdal:merge", {
            "INPUT": dem_inputs,
            "PCT": False,
            "SEPARATE": False,
            "NODATA_INPUT": nodata,
            "NODATA_OUTPUT": nodata,
            "OPTIONS": "",
            "CREATION_OPTIONS": "",
            "EXTRA": "",
            "DATA_TYPE": data_type,
            "OUTPUT": str(merged),
        })
        source = str(merged)

    # --- actual terrain: target CRS, original resolution -------------------
    dem_actual = outputs["dem_actual"]
    common.run_algorithm("gdal:warpreproject", {
        "INPUT": source,
        "SOURCE_CRS": None,
        "TARGET_CRS": target_crs,
        "RESAMPLING": resampling,
        "NODATA": nodata,
        "TARGET_RESOLUTION": None,
        "OPTIONS": "",
        "CREATION_OPTIONS": "",
        "DATA_TYPE": data_type,
        "TARGET_EXTENT": None,
        "TARGET_EXTENT_CRS": None,
        "MULTITHREADING": True,
        "EXTRA": "",
        "OUTPUT": dem_actual,
    })

    # --- hydrologic terrain: the working grid ------------------------------
    # Without an explicit working resolution the working grid is the grid of
    # the actual terrain, so the two files stay separable but identical in
    # geometry. With one, the grid is snapped to the target CRS origin.
    working = params.get("working_resolution_m")
    extra = ""
    target_resolution = None
    if working:
        target_resolution = float(working)
        extra = f"-tr {working} {working} -tap"
    dem_hydro = outputs["dem_hydro"]
    common.run_algorithm("gdal:warpreproject", {
        "INPUT": dem_actual,
        "SOURCE_CRS": None,
        "TARGET_CRS": target_crs,
        "RESAMPLING": resampling,
        "NODATA": nodata,
        "TARGET_RESOLUTION": target_resolution,
        "OPTIONS": "",
        "CREATION_OPTIONS": "",
        "DATA_TYPE": data_type,
        "TARGET_EXTENT": None,
        "TARGET_EXTENT_CRS": None,
        "MULTITHREADING": True,
        "EXTRA": extra,
        "OUTPUT": dem_hydro,
    })

    # --- hillshade for visual QC ------------------------------------------
    hillshade = outputs.get("hillshade")
    hillshade_params = params.get("hillshade") or {}
    if hillshade:
        common.run_algorithm("gdal:hillshade", {
            "INPUT": dem_hydro,
            "BAND": 1,
            "Z_FACTOR": float(hillshade_params.get("z_factor", 1.0)),
            "SCALE": float(hillshade_params.get("scale", 1.0)),
            "AZIMUTH": float(hillshade_params.get("azimuth", 315.0)),
            "ALTITUDE": float(hillshade_params.get("altitude", 45.0)),
            "COMPUTE_EDGES": False,
            "ZEVENBERGEN": False,
            "COMBINED": False,
            "MULTIDIRECTIONAL": False,
            "OPTIONS": "",
            "CREATION_OPTIONS": "",
            "EXTRA": "",
            "OUTPUT": hillshade,
        })

    # --- manifests ---------------------------------------------------------
    actual_meta = common.raster_meta(dem_actual)
    hydro_meta = common.raster_meta(dem_hydro)
    gt = hydro_meta["geotransform"]
    grid_id = "g" + common.sha256_of(dem_hydro)[:12]

    grid_manifest = {
        "schema_version": "1.0",
        "stage": "S01_terrain",
        "grid_id": grid_id,
        "crs": {"authid": hydro_meta["crs_authid"], "wkt": hydro_meta["crs_wkt"],
                "source": params.get("crs_source")},
        "transform": gt,
        "origin": [gt[0], gt[3]],
        "width": hydro_meta["width"],
        "height": hydro_meta["height"],
        "resolution_x": abs(gt[1]),
        "resolution_y": abs(gt[5]),
        "cell_area_m2": abs(gt[1]) * abs(gt[5]),
        "nodata": hydro_meta["nodata"],
        "vertical_unit": {
            "unit_type": hydro_meta["unit_type"],
            "offset": hydro_meta["offset"],
            "scale": hydro_meta["scale"],
            "metadata": hydro_meta["metadata"],
        },
        "extent": {
            "xmin": gt[0],
            "xmax": gt[0] + hydro_meta["width"] * gt[1],
            "ymin": gt[3] + hydro_meta["height"] * gt[5],
            "ymax": gt[3],
        },
        "dem_actual": {"path": str(dem_actual), "sha256": common.sha256_of(dem_actual),
                       "crs_authid": actual_meta["crs_authid"],
                       "resolution_x": abs(actual_meta["geotransform"][1]),
                       "resolution_y": abs(actual_meta["geotransform"][5]),
                       "width": actual_meta["width"], "height": actual_meta["height"],
                       "nodata": actual_meta["nodata"]},
        "dem_hydro": {"path": str(dem_hydro), "sha256": common.sha256_of(dem_hydro),
                      "width": hydro_meta["width"], "height": hydro_meta["height"],
                      "nodata": hydro_meta["nodata"]},
        "drainage_log": "02_drainage/drainage_log.json",
        "source_dems": params.get("source_dems") or [],
        "working_resolution_m": working,
        "resampling": params.get("resampling", "Bilinear"),
        "depression_filling": False,
        "stream_burning": False,
        "tool_versions": common.tool_versions(),
    }
    common.write_json(outputs["grid_manifest"], grid_manifest)

    dem_stats = {
        "schema_version": "1.0",
        "stage": "S01_terrain",
        "grid_id": grid_id,
        "dem_actual": raster_statistics(dem_actual),
        "dem_hydro": raster_statistics(dem_hydro),
        "vertical_unit": grid_manifest["vertical_unit"],
        "tool_versions": common.tool_versions(),
    }
    if hillshade:
        dem_stats["hillshade"] = raster_statistics(hillshade)
    common.write_json(outputs["dem_stats"], dem_stats)

    common.finish(params, {
        "grid_id": grid_id,
        "grid_manifest": grid_manifest,
        "dem_stats": dem_stats,
    })


if __name__ == "__main__":
    main()
