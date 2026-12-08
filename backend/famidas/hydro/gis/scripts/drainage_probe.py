"""Drainage probe: run ``grass:r.watershed`` on one raster and dump the result.

Runs inside the QGIS Python runtime.

The script is used by the synthetic DEM builder. The bridge positions of the
test case have to be taken from the *same* drainage that the pipeline uses
later, and only the QGIS runtime can produce that drainage: the backend Python
has neither GRASS nor GDAL. The drainage rasters are therefore written as
``.npy`` so that the backend can read the numbers without a raster library.

The parameters are the same as in ``s02_drainage.py`` - single flow direction
(``-s``) and positive accumulation (``-a``) - so that the probe and the
pipeline describe the drainage in one and the same way.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402


def main():
    params = common.load_params()
    common.start_qgis()
    import numpy as np

    outputs = params["outputs"]
    threshold = int(params["threshold_cells"])
    memory = int(params.get("memory_mb", 300))
    for name in ("flowacc", "flowdir", "stream"):
        Path(outputs[name]).parent.mkdir(parents=True, exist_ok=True)

    common.run_algorithm("grass:r.watershed", {
        "elevation": params["elevation"],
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

    flowacc = common.band_array(outputs["flowacc"])
    flowdir = common.band_array(outputs["flowdir"])
    np.save(params["flowacc_npy"], flowacc)
    np.save(params["flowdir_npy"], flowdir)
    stream, _ = common.nodata_mask(outputs["stream"])

    common.finish(params, {
        "flowacc_max": float(np.max(flowacc)) if flowacc.size else None,
        "flowacc_min": float(np.min(flowacc)) if flowacc.size else None,
        "negative_accumulation_cells": int((flowacc < 0).sum()),
        "stream_cells": int(stream.sum()),
        "tool_versions": common.tool_versions(),
    })


if __name__ == "__main__":
    main()
