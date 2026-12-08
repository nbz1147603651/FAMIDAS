"""Scripts that run inside the QGIS Python runtime.

The scripts are started by :mod:`backend.famidas.hydro.gis.runner` as

    python-qgis.bat <script>.py <params.json>

They never import the backend package; everything travels through the JSON
parameter file and the JSON result file.
"""
