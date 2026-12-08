"""Write a synthetic DEM (NumPy array) to a GeoTIFF.

Runs inside the QGIS Python runtime. The backend builds the surface with
NumPy, stores it as ``.npy`` and lets this script turn it into a GeoTIFF with
the right CRS, grid and NoData value.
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
    from osgeo import gdal, osr

    surface = np.load(params["surface_npy"])
    origin_x, origin_y = params["origin"]
    pixel_x, pixel_y = params["pixel_size"]
    nodata = float(params.get("nodata", -9999.0))
    output = Path(params["output"])
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()

    rows, cols = surface.shape
    driver = gdal.GetDriverByName("GTiff")
    dataset = driver.Create(str(output), cols, rows, 1, gdal.GDT_Float32,
                             options=["COMPRESS=DEFLATE", "TILED=YES"])
    dataset.SetGeoTransform((float(origin_x), float(pixel_x), 0.0,
                             float(origin_y), 0.0, -float(pixel_y)))
    spatial = osr.SpatialReference()
    spatial.ImportFromEPSG(int(str(params["crs"]).split(":")[-1]))
    dataset.SetProjection(spatial.ExportToWkt())
    band = dataset.GetRasterBand(1)
    band.WriteArray(surface.astype("float32"))
    band.SetNoDataValue(nodata)
    band.SetDescription("elevation")
    dataset.FlushCache()
    dataset = None

    meta = common.raster_meta(output)
    common.finish(params, {
        "path": str(output),
        "width": meta["width"], "height": meta["height"],
        "geotransform": meta["geotransform"], "crs_authid": meta["crs_authid"],
        "nodata": meta["nodata"],
    })


if __name__ == "__main__":
    main()
