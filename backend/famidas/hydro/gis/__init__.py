"""GIS side of the hydrology module: QGIS executor, stages S00-S05, synthetic data.

The backend never imports GDAL, GRASS or PyQGIS. Everything that touches a
raster or a vector is executed in the QGIS runtime through :mod:`.runner`;
this package owns the orchestration, the contracts and the checks.

* :mod:`.runner`   starts ``python-qgis.bat`` / ``qgis_process-qgis.bat``
* :mod:`.stages`   the stage classes S00-S05 and the pure parameter rules
* :mod:`.synthetic` a synthetic DEM and bridge table for the smoke test
* ``scripts/``      the scripts that run inside the QGIS Python

See ``docs/hydro-module-design.md`` for the stage table and data contracts.
"""
