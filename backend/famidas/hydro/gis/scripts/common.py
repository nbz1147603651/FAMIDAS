"""Helpers shared by the scripts that run inside the QGIS Python runtime.

The scripts communicate with the backend through one JSON parameter file and
one JSON result file; nothing is shared in memory and no backend module is
imported here.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from pathlib import Path


#: The application object has to stay alive: once it is collected the C++
#: side tears down the processing registry and every algorithm disappears.
_APP = None


# --------------------------------------------------------------------- setup
def start_qgis():
    """Initialise a headless QGIS application with the processing framework."""
    global _APP
    if _APP is not None:
        return _APP
    root = Path(os.environ.get("OSGEO4W_ROOT", r"D:\Program Files\QGIS 4.2.3"))
    plugins = root / "apps" / "qgis" / "python" / "plugins"
    if str(plugins) not in sys.path:
        sys.path.insert(0, str(plugins))
    from qgis.core import QgsApplication
    app = QgsApplication([], False)
    app.initQgis()
    from processing.core.Processing import Processing
    Processing.initialize()
    _APP = app
    return _APP


def load_params():
    """Read the JSON parameter file given on the command line."""
    if len(sys.argv) < 2:
        raise SystemExit("缺少参数文件")
    path = Path(sys.argv[1])
    return json.loads(path.read_text(encoding="utf-8"))


def write_result(params, payload):
    """Write the JSON result file the backend reads back."""
    path = Path(params["result_json"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False,
                               indent=2, default=str), encoding="utf-8")
    return path


def finish(params, payload):
    """Write the result and stop the interpreter on purpose.

    The destructors of the QGIS/GDAL runtime can crash the process after the
    work is done - the access violation 0xC0000005 happens in the teardown of
    the QGIS application, after ``main()`` has returned. The result is
    complete when this function is called, so the interpreter is stopped here
    explicitly: the exit code then reports the real outcome, and the crash of
    the destructor can no longer hide a failure. The function is only reached
    on the successful path - an exception keeps the non-zero exit code.
    """
    write_result(params, payload)
    sys.stdout.flush()
    sys.stderr.flush()
    if _APP is not None:
        try:
            _APP.exitQgis()
        except Exception:  # noqa: BLE001 - the teardown is best effort
            pass
    os._exit(0)


def write_json(path, payload):
    """Write an auxiliary JSON product (manifest, log) next to the stage output."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False,
                                 indent=2, default=str), encoding="utf-8")
    return target


# ---------------------------------------------------------------- algorithms
def run_algorithm(algorithm, parameters):
    """``processing.run`` with a runtime check of the parameter names.

    The identifiers and parameter names are read from the installed QGIS, so a
    version change fails loudly instead of silently ignoring an argument.
    """
    import processing
    from qgis.core import QgsApplication
    registry = QgsApplication.processingRegistry()
    alg = registry.algorithmById(algorithm)
    if alg is None:
        raise RuntimeError(f"本机 QGIS 未提供算法 {algorithm}")
    known = {definition.name() for definition in alg.parameterDefinitions()}
    unknown = sorted(set(parameters) - known)
    if unknown:
        raise RuntimeError(f"{algorithm} 不接受参数 {unknown}；本机可用参数：{sorted(known)}")
    return processing.run(algorithm, parameters)


def enum_options(algorithm, parameter):
    """Display names of the options of an enum parameter."""
    from qgis.core import QgsApplication
    registry = QgsApplication.processingRegistry()
    alg = registry.algorithmById(algorithm)
    if alg is None:
        raise RuntimeError(f"本机 QGIS 未提供算法 {algorithm}")
    definition = alg.parameterDefinition(parameter)
    return [str(option) for option in (definition.options() if hasattr(definition, "options") else [])]


def enum_value(algorithm, parameter, needle, default=None):
    """Index of the enum option whose name contains ``needle`` (case-insensitive).

    The index is what ``processing.run`` expects; the display name is read
    from the installed QGIS so that a renamed or reordered option cannot be
    silently mis-selected.
    """
    options = enum_options(algorithm, parameter)
    for index, option in enumerate(options):
        if needle.lower() in option.lower():
            return index
    if default is not None:
        return default
    raise RuntimeError(f"{algorithm}.{parameter} 中没有选项 {needle}；"
                       f"本机可用选项：{options}")


def tool_versions():
    """Versions of the tools that took part in the computation."""
    from osgeo import gdal
    from qgis.core import Qgis
    versions = {"qgis": Qgis.QGIS_VERSION, "gdal": gdal.VersionInfo("RELEASE_NAME")}
    grass_base = os.environ.get("GISBASE")
    if grass_base:
        version_file = Path(grass_base) / "etc" / "VERSIONNUMBER"
        if version_file.is_file():
            versions["grass"] = version_file.read_text(encoding="utf-8",
                                                       errors="replace").strip().split(" ")[0]
    return versions


# ------------------------------------------------------------------- rasters
def raster_meta(path):
    """Grid description of one raster: geotransform, size, CRS, nodata."""
    from osgeo import gdal, osr
    dataset = gdal.Open(str(path))
    if dataset is None:
        raise RuntimeError(f"无法打开栅格：{path}")
    band = dataset.GetRasterBand(1)
    wkt = dataset.GetProjection() or ""
    authid = ""
    if wkt:
        spatial = osr.SpatialReference()
        spatial.ImportFromWkt(wkt)
        code = spatial.GetAuthorityCode(None)
        authid = f"EPSG:{code}" if code else ""
    domains = list(dataset.GetMetadataDomainList() or [])
    metadata = {"": dict(dataset.GetMetadata() or {})}
    for domain in domains:
        try:
            metadata[domain] = dict(dataset.GetMetadata(domain) or {})
        except Exception:  # noqa: BLE001 - a domain may refuse to be read
            metadata[domain] = {}
    result = {
        "path": str(path),
        "width": dataset.RasterXSize,
        "height": dataset.RasterYSize,
        "bands": dataset.RasterCount,
        "geotransform": list(dataset.GetGeoTransform()),
        "crs_wkt": wkt,
        "crs_authid": authid,
        "nodata": band.GetNoDataValue(),
        "dtype": gdal.GetDataTypeName(band.DataType),
        "unit_type": band.GetUnitType(),
        "offset": band.GetOffset(),
        "scale": band.GetScale(),
        "metadata": metadata,
    }
    dataset = None  # release the GDAL handle before the interpreter is torn down
    return result


def band_array(path, band=1):
    """Values of one band as a numpy array."""
    import numpy as np
    from osgeo import gdal
    dataset = gdal.Open(str(path))
    if dataset is None:
        raise RuntimeError(f"无法打开栅格：{path}")
    array = dataset.GetRasterBand(band).ReadAsArray()
    dataset = None
    return array


def nodata_mask(path, band=1):
    """Boolean mask of the cells that carry data, plus the values themselves."""
    import numpy as np
    from osgeo import gdal
    dataset = gdal.Open(str(path))
    if dataset is None:
        raise RuntimeError(f"无法打开栅格：{path}")
    raster_band = dataset.GetRasterBand(band)
    values = raster_band.ReadAsArray().astype("float64")
    nodata = raster_band.GetNoDataValue()
    dataset = None
    if nodata is None:
        return np.isfinite(values), values
    return (~np.isclose(values, float(nodata))), values


def nodata_value(path, band=1):
    """The NoData value of a band, or ``None`` when the band has none."""
    from osgeo import gdal
    dataset = gdal.Open(str(path))
    if dataset is None:
        raise RuntimeError(f"无法打开栅格：{path}")
    nodata = dataset.GetRasterBand(band).GetNoDataValue()
    dataset = None
    return nodata


def pixel_center(geotransform, row, col):
    """Map coordinates of the centre of one cell."""
    gt = list(geotransform)
    x = gt[0] + (col + 0.5) * gt[1] + (row + 0.5) * gt[2]
    y = gt[3] + (col + 0.5) * gt[4] + (row + 0.5) * gt[5]
    return x, y


def cell_index(geotransform, width, height, x, y):
    """Row and column of the cell that contains ``(x, y)``; ``None`` if outside."""
    gt = list(geotransform)
    if gt[2] == 0 and gt[5] != 0:
        col = int(math.floor((x - gt[0]) / gt[1]))
        row = int(math.floor((y - gt[3]) / gt[5]))
    elif gt[5] == 0 and gt[1] != 0:
        col = int(math.floor((x - gt[0]) / gt[1]))
        row = int(math.floor((y - gt[3]) / gt[4]))
    else:
        return None
    if 0 <= col < width and 0 <= row < height:
        return row, col
    return None


def sha256_of(path):
    """SHA-256 of a file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


# ------------------------------------------------------------------- vectors
def wkb_type(name):
    """The QGIS geometry type of a layer, read from the installed QGIS."""
    from qgis.core import Qgis
    try:
        return getattr(Qgis.WkbType, name)
    except AttributeError:  # pragma: no cover - older QGIS
        from qgis.core import QgsWkbTypes
        return getattr(QgsWkbTypes, name)


def write_vector(path, layer_name, crs_authid, fields, features, driver="GPKG",
                 layer_options=None, geometry_type="MultiPolygon"):
    """Write features to a vector file and return the layer metadata.

    ``fields`` is a list of ``(name, type)`` pairs, ``features`` a list of
    ``(geometry_wkt, attribute_dict)`` pairs. The geometry is read back from
    the file afterwards so that the caller can report the CRS that was really
    written.

    ``geometry_type`` has to match the features: a line written into a
    polygon layer makes the GeoPackage driver complain and crash.
    """
    from qgis.core import (QgsCoordinateReferenceSystem, QgsFeature, QgsField,
                           QgsFields, QgsGeometry, QgsProject, QgsVectorFileWriter)
    from qgis.PyQt.QtCore import QVariant
    crs = QgsCoordinateReferenceSystem(crs_authid) if crs_authid else QgsCoordinateReferenceSystem()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = QgsVectorFileWriter.driverForExtension(target.suffix)
    options.fileEncoding = "UTF-8"
    options.layerName = layer_name
    options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
    if layer_options:
        options.layerOptions = list(layer_options)
    fields_def = QgsFields()
    for name, kind in fields:
        if kind == "int":
            fields_def.append(QgsField(name, QVariant.Int))
        elif kind == "double":
            fields_def.append(QgsField(name, QVariant.Double))
        else:
            fields_def.append(QgsField(name, QVariant.String))
    writer = QgsVectorFileWriter.create(str(target), fields_def, wkb_type(geometry_type),
                                        crs, QgsProject.instance().transformContext(), options)
    if writer.hasError() != QgsVectorFileWriter.NoError:
        raise RuntimeError(f"无法写入 {target}：{writer.errorMessage()}")
    for geometry, attributes in features:
        feature = QgsFeature(fields_def)
        feature.setGeometry(QgsGeometry.fromWkt(geometry))
        for name, _ in fields:
            feature.setAttribute(name, attributes.get(name))
        writer.addFeature(feature)
    del writer
    return {"path": str(target), "layer": layer_name, "driver": driver,
            "crs_authid": crs_authid, "crs_read_back": read_back_crs(target)}


def read_back_crs(path):
    """CRS of a written vector file, read back from the file itself."""
    from qgis.core import QgsVectorLayer
    layer = QgsVectorLayer(str(path), "check", "ogr")
    if not layer.isValid():
        return None
    return layer.crs().authid()
