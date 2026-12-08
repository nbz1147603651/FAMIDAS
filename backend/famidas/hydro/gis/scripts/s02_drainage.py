"""S02 流向与汇流累积: one D8 drainage run for the whole DEM.

Runs inside the QGIS Python runtime.

The drainage direction and the flow accumulation come from a single
``grass:r.watershed`` run with the single flow direction flag switched on
(``-s``). The stream network is extracted by ``grass:r.stream.extract`` from
*that* accumulation raster, so flow direction, accumulation and streams all
share one source. The whole DEM is processed once; the per-bridge stages
reuse the products.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402


def value_histogram(values, nodata=None):
    """Small histogram of the raster values (used for the drainage encoding)."""
    import numpy as np
    if nodata is not None:
        values = values[~np.isclose(values.astype("float64"), float(nodata))]
    unique, counts = np.unique(values, return_counts=True)
    return [{"value": float(value), "count": int(count)}
            for value, count in zip(unique.tolist(), counts.tolist())]


def main():
    params = common.load_params()
    common.start_qgis()
    import numpy as np

    outputs = params["outputs"]
    elevation = params["elevation"]
    temp_dir = Path(params["temp_dir"])
    temp_dir.mkdir(parents=True, exist_ok=True)
    threshold = int(params["threshold_cells"])
    memory = int(params.get("memory_mb", 300))

    timings = {}

    # --- one r.watershed run for the whole DEM -----------------------------
    # -s : single flow direction (D8) - the same raster is later used by
    #      r.water.outlet, so no other direction convention can sneak in.
    # -a : keep the flow accumulation positive. GRASS reports the
    #      accumulation of cells that drain into a depression as a negative
    #      number to flag that the value is likely underestimated; the sign
    #      would break the area estimate and the stream threshold.
    started = time.time()
    common.run_algorithm("grass:r.watershed", {
        "elevation": elevation,
        "depression": None,
        "flow": None,
        "disturbed_land": None,
        "blocking": None,
        "threshold": threshold,
        "max_slope_length": None,
        "convergence": None,
        "memory": memory,
        "-s": True,
        "-m": False,
        "-4": False,
        "-a": True,
        "-b": False,
        "accumulation": outputs["flowacc"],
        "drainage": outputs["flowdir"],
        "stream": outputs["stream"],
        "GRASS_REGION_PARAMETER": None,
        "GRASS_REGION_CELLSIZE_PARAMETER": 0,
        "GRASS_RASTER_FORMAT_OPT": "",
        "GRASS_RASTER_FORMAT_META": "",
    })
    timings["r.watershed"] = round(time.time() - started, 2)

    # --- inspect the products ----------------------------------------------
    flowdir = common.band_array(outputs["flowdir"])
    flowacc = common.band_array(outputs["flowacc"])
    stream, _ = common.nodata_mask(outputs["stream"])
    stream_nodata = common.nodata_value(outputs["stream"])

    codes = np.abs(flowdir.astype("int32"))
    outside = int((codes > 8).sum())
    negative_dir = int((flowdir < 0).sum())
    negative_acc = int((flowacc < 0).sum())
    stream_cells = int(stream.sum())

    elevation_meta = common.raster_meta(elevation)
    gt = elevation_meta["geotransform"]

    log = {
        "schema_version": "1.0",
        "stage": "S02_drainage",
        "source": "single r.watershed run for the whole DEM",
        "algorithms": {
            "drainage": {"id": "grass:r.watershed", "single_flow_direction": True,
                         "parameters": {"elevation": elevation, "threshold": threshold,
                                        "memory": memory, "-s": True, "-a": True,
                                        "-b": False, "-4": False, "-m": False}},
            "stream": {"id": "grass:r.watershed (stream output of the same run)",
                       "parameters": {"threshold": threshold,
                                      "rule": "cells whose flow accumulation reaches "
                                              "the threshold are the river network"}},
        },
        "threshold": {"area_km2": params.get("threshold_km2"),
                      "cells": threshold,
                      "rule": "threshold_cells = ceil(A_km2 * 1e6 / abs(dx*dy))"},
        "accumulation_convention": {
            "source": "grass:r.watershed（单流向 -s，正累积 -a）",
            "threshold_rule": "阈值按像元面积换算："
                              "threshold_cells = ceil(A_km2 * 1e6 / abs(dx*dy))，"
                              "dx/dy 用未四舍五入的工作网格分辨率",
            "cell_count": "按 r.watershed 的定义，累积量为上游贡献像元数加当前像元 1"
                          "（手册 B:441）",
            "tolerance": "某些实现是否计入当前像元可能差一个格，"
                         "需用同一算法口径核查（手册 A:357）；"
                         "本模块的面积换算与流向追踪均取自同一次 r.watershed 运行",
            "boundary_effect": "r.watershed 累积不传播 DEM 最外一圈像元的贡献，"
                               "域出口像元以负流向标记累积可能低估；"
                               "本模块的 D8 树按流向栅格重算，含边界像元，"
                               "故两者在边界附近存在已知差额（手册 B:445）",
            "area_rule": "累积量 × abs(dx×dy) = 格网内贡献面积",
        },
        "region": {"extent": "GRASS_REGION_PARAMETER=None (taken from the elevation raster)",
                   "cellsize": params.get("cellsize", 0),
                   "xmin": gt[0], "xmax": gt[0] + elevation_meta["width"] * gt[1],
                   "ymin": gt[3] + elevation_meta["height"] * gt[5], "ymax": gt[3],
                   "cellsize_x": abs(gt[1]), "cellsize_y": abs(gt[5]),
                   "width": elevation_meta["width"], "height": elevation_meta["height"]},
        "outputs": {
            "flowdir_d8": outputs["flowdir"],
            "flowacc_d8": outputs["flowacc"],
            "stream": outputs["stream"],
        },
        "encoding": {"scheme": "GRASS r.watershed drainage",
                     "values": {"1": "NE", "2": "N", "3": "NW", "4": "W",
                                "5": "SW", "6": "S", "7": "SE", "8": "E"},
                     "sign_rule": "negative values keep the direction but mark cells "
                                  "whose accumulated flow is likely underestimated",
                     "invalid_cells": outside},
        "statistics": {
            "flowdir_negative_cells": negative_dir,
            "flowacc_negative_cells": negative_acc,
            "flowacc_max": float(np.max(flowacc)) if flowacc.size else None,
            "flowacc_min": float(np.min(flowacc)) if flowacc.size else None,
            "stream_cells": stream_cells,
            "stream_values": value_histogram(
                common.band_array(outputs["stream"]), stream_nodata)[:12],
        },
        "timings_seconds": timings,
        "tool_versions": common.tool_versions(),
    }
    common.write_json(outputs["drainage_log"], log)

    common.finish(params, {
        "drainage_log": log,
        "negative_direction_cells": negative_dir,
        "negative_accumulation_cells": negative_acc,
        "stream_cells": stream_cells,
        "invalid_direction_cells": outside,
        "timings": timings,
    })


if __name__ == "__main__":
    main()
