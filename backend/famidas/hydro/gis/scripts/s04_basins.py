"""S04 逐桥流域: one basin per bridge from the shared D8 drainage.

Runs inside the QGIS Python runtime.

For every bridge the outlet cell is turned into a basin with
``grass:r.water.outlet`` - the *same* drainage raster that S02 produced, so
no other direction convention can sneak in. The basin raster is polygonised,
only the features with the basin value are kept and they are dissolved into
one (possibly multi-part) geometry. The largest polygon is never picked on
its own.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

BASIN_FIELDS = [
    ("bridge_id", "str"), ("hms_name", "str"), ("area_km2", "double"),
    ("area_e_km2", "double"), ("parts", "int"), ("outlet_x", "double"),
    ("outlet_y", "double"), ("snap_m", "double"), ("cell_count", "int"),
    ("source", "str"),
]

SHP_FIELDS = [
    ("bridge_id", "str"), ("hms_name", "str"), ("Name", "str"),
    ("area_km2", "double"), ("area_e_km2", "double"), ("parts", "int"),
    ("outlet_x", "double"), ("outlet_y", "double"),
]


def planar_area(geometry):
    """Area of the geometry in the coordinate system of the layer (m2)."""
    return float(geometry.area())


def ellipsoid_area(geometry, source_crs):
    """Area of the geometry on the WGS84 ellipsoid (m2)."""
    from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                           QgsDistanceArea, QgsGeometry, QgsProject)
    target = QgsCoordinateReferenceSystem("EPSG:4326")
    context = QgsProject.instance().transformContext()
    moved = QgsGeometry(geometry)
    moved.transform(QgsCoordinateTransform(source_crs, target, context))
    area = QgsDistanceArea()
    area.setSourceCrs(target, context)
    area.setEllipsoid("WGS84")
    return float(area.measureArea(moved))


#: Intersections below this area are numerical noise of the polygon operations.
OVERLAP_TOLERANCE_M2 = 1.0


def overlap_pairs(geometries):
    """Pairwise intersection area of the basins.

    The manuals disagree about the archived basins: A:582 states that the ten
    basins do not overlap, B:576 says that this still has to be checked with
    the real outlets and boundaries. The overlap is therefore measured on the
    real geometry instead of being assumed.
    """
    overlaps = []
    total = 0.0
    for index, (id_a, geom_a) in enumerate(geometries):
        for id_b, geom_b in geometries[index + 1:]:
            if not geom_a.boundingBox().intersects(geom_b.boundingBox()):
                continue
            common = geom_a.intersection(geom_b)
            if common is None or common.isEmpty():
                continue
            area_m2 = float(common.area())
            if area_m2 <= OVERLAP_TOLERANCE_M2:
                continue
            smaller = min(float(geom_a.area()), float(geom_b.area()))
            overlaps.append({
                "a": id_a,
                "b": id_b,
                "overlap_m2": round(area_m2, 3),
                "overlap_km2": round(area_m2 / 1e6, 6),
                "pct_of_smaller": (round(area_m2 / smaller * 100, 4)
                                   if smaller else None),
            })
            total += area_m2
    return overlaps, round(total, 3)


def main():
    params = common.load_params()
    common.start_qgis()
    import numpy as np
    from qgis.core import QgsCoordinateReferenceSystem, QgsGeometry, QgsVectorLayer

    outputs = params["outputs"]
    temp_dir = Path(params["temp_dir"])
    temp_dir.mkdir(parents=True, exist_ok=True)
    flowdir = params["flowdir"]
    crs_authid = params["target_crs"]
    crs = QgsCoordinateReferenceSystem(crs_authid)

    grid = common.raster_meta(params["dem_hydro"])
    gt = grid["geotransform"]
    cell_area = abs(gt[1]) * abs(gt[5])

    basin_features = []
    basin_geometries = []
    details = []
    for bridge in params["bridges"]:
        bridge_id = bridge["bridge_id"]
        started = time.time()
        basin_raster = temp_dir / f"basin_{bridge_id}.tif"
        common.run_algorithm("grass:r.water.outlet", {
            "input": flowdir,
            "coordinates": f"{float(bridge['x_snap']):.6f},{float(bridge['y_snap']):.6f}",
            "output": str(basin_raster),
            "GRASS_REGION_PARAMETER": None,
            "GRASS_REGION_CELLSIZE_PARAMETER": 0,
            "GRASS_RASTER_FORMAT_OPT": "",
            "GRASS_RASTER_FORMAT_META": "",
        })

        values, _ = common.nodata_mask(basin_raster)
        raw = common.band_array(basin_raster)
        unique = sorted(int(value) for value in np.unique(raw[values]).tolist())
        basin_value = 1
        deviation = None
        if basin_value not in unique:
            candidates = [value for value in unique if value != 0]
            if len(candidates) == 1:
                basin_value = candidates[0]
                deviation = (f"r.water.outlet 的流域栅格值不是 1 而是 {basin_value}，"
                             f"已按实际值提取")
            else:
                raise RuntimeError(f"{bridge_id}: 流域栅格值无法确定：{unique}")
        mask = (raw == basin_value)
        cell_count = int(mask.sum())
        touches_edge = bool(mask[0, :].any() or mask[-1, :].any()
                            or mask[:, 0].any() or mask[:, -1].any())

        polygonized = temp_dir / f"polygonized_{bridge_id}.gpkg"
        common.run_algorithm("gdal:polygonize", {
            "INPUT": str(basin_raster),
            "BAND": 1,
            "FIELD": "DN",
            "EIGHT_CONNECTEDNESS": False,
            "EXTRA": "",
            "OUTPUT": str(polygonized),
        })
        extracted = temp_dir / f"extracted_{bridge_id}.gpkg"
        common.run_algorithm("native:extractbyexpression", {
            "INPUT": str(polygonized),
            "EXPRESSION": f'"DN" = {basin_value}',
            "OUTPUT": str(extracted),
        })
        dissolved = temp_dir / f"dissolved_{bridge_id}.gpkg"
        common.run_algorithm("native:dissolve", {
            "INPUT": str(extracted),
            "FIELD": [],
            "SEPARATE_DISJOINT": False,
            "OUTPUT": str(dissolved),
        })

        layer = QgsVectorLayer(str(dissolved), "basin", "ogr")
        if not layer.isValid() or layer.featureCount() == 0:
            raise RuntimeError(f"{bridge_id}: 流域矢量为空")
        geometry = QgsGeometry(next(layer.getFeatures()).geometry())
        geometry.convertToMultiType()
        parts = len(geometry.asMultiPolygon())

        area_m2 = planar_area(geometry)
        area_ell_m2 = ellipsoid_area(geometry, crs)
        cell_area_km2 = cell_count * cell_area / 1e6
        area_km2 = area_m2 / 1e6
        area_ell_km2 = area_ell_m2 / 1e6
        difference_pct = (area_km2 - cell_area_km2) / cell_area_km2 * 100 if cell_area_km2 else None

        attributes = {
            "bridge_id": bridge_id,
            "hms_name": bridge.get("hms_name") or "",
            "area_km2": round(area_km2, 6),
            "area_e_km2": round(area_ell_km2, 6),
            "parts": parts,
            "outlet_x": float(bridge["x_snap"]),
            "outlet_y": float(bridge["y_snap"]),
            "snap_m": float(bridge["snap_m"]) if bridge.get("snap_m") is not None else None,
            "cell_count": cell_count,
            "source": "grass:r.water.outlet + gdal:polygonize + native:dissolve",
        }
        basin_features.append((geometry.asWkt(), attributes))
        basin_geometries.append((bridge_id, geometry))
        details.append({
            "bridge_id": bridge_id,
            "hms_name": attributes["hms_name"],
            "area_geometry_km2": round(area_km2, 6),
            "area_ellipsoid_km2": round(area_ell_km2, 6),
            "area_basis": "planar",
            "area_from_cells_km2": round(cell_area_km2, 6),
            "area_difference_pct": round(difference_pct, 4) if difference_pct is not None else None,
            "cell_count": cell_count,
            "cell_area_m2": cell_area,
            "parts": parts,
            "touches_dem_edge": touches_edge,
            "basin_value": basin_value,
            "basin_value_deviation": deviation,
            "outlet_x": attributes["outlet_x"],
            "outlet_y": attributes["outlet_y"],
            "snap_m": attributes["snap_m"],
            "seconds": round(time.time() - started, 2),
        })

    gpkg = common.write_vector(outputs["basins_gpkg"], "basins", crs_authid,
                               BASIN_FIELDS, basin_features, driver="GPKG")
    geojson = common.write_vector(outputs["basins_geojson"], "basins", crs_authid,
                                  BASIN_FIELDS, basin_features, driver="GeoJSON",
                                  layer_options=["RFC7946=NO"])
    shp = common.write_vector(outputs["subbasin_shp"], "subbasin_hms", crs_authid,
                              SHP_FIELDS, basin_features, driver="ESRI Shapefile")

    overlaps, overlap_total_m2 = overlap_pairs(basin_geometries)

    common.finish(params, {
        "basins": details,
        "overlaps": overlaps,
        "overlap_total_m2": overlap_total_m2,
        "products": {
            "basins_gpkg": gpkg, "basins_geojson": geojson, "subbasin_shp": shp,
        },
        "crs": {"authid": crs_authid, "wkt": crs.toWkt()},
        "cell_area_m2": cell_area,
    })


if __name__ == "__main__":
    main()
