"""Hydrology module: DEM -> watersheds -> HEC-HMS 4.14 -> DSS -> LaTeX.

The module never re-implements terrain or hydrologic algorithms. It orchestrates
three isolated runtimes and owns only the contracts, checks and layout between
them:

* QGIS Python (PyQGIS + GRASS + GDAL)   -> ``hydro.gis``
* HEC-HMS 4.14 Jython (solver + DSS)    -> ``hydro.hms``
* backend CPython (validation, figures, LaTeX) -> ``hydro.report``

See ``docs/hydro-module-design.md`` for the stage table and data contracts.
"""
