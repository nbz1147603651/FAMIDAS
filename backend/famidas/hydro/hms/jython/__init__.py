"""Scripts that run inside the HEC-HMS Jython 2.7 interpreter.

The scripts never import the FAMIDAS backend: they read a JSON parameter file
and write a JSON result file, so the only contract between the backend and
the HMS runtime is the file system.
"""
