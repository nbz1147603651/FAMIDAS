"""Pure-numpy D8 helpers for the longest-flow-path computation.

The module is imported twice: by the QGIS-side script (as a top-level module,
because the script directory is on ``sys.path``) and by the backend unit
tests. It must therefore stay free of GDAL and QGIS imports.

GRASS ``r.watershed`` drainage encoding::

    1 = NE, 2 = N, 3 = NW, 4 = W, 5 = SW, 6 = S, 7 = SE, 8 = E

A negative value carries the same direction; GRASS marks cells whose
accumulated flow is likely underestimated - typically the cells that drain out
of the analysed domain - with a negative number, so the magnitude is the
direction and the sign is a quality flag.
"""
from __future__ import annotations

import math

import numpy as np

GRASS_DIRECTIONS = {
    1: (-1, 1), 2: (-1, 0), 3: (-1, -1), 4: (0, -1),
    5: (1, -1), 6: (1, 0), 7: (1, 1), 8: (0, 1),
}


def direction_codes(flowdir):
    """Absolute direction codes (1-8); 0 means "no outflow"."""
    return np.abs(flowdir.astype("int32"))


def downstream_index(flowdir, valid=None):
    """Flat index of the D8 downstream neighbour of every cell (-1 = none)."""
    codes = direction_codes(flowdir)
    rows, cols = flowdir.shape
    row_index = np.broadcast_to(np.arange(rows)[:, None], (rows, cols))
    col_index = np.broadcast_to(np.arange(cols)[None, :], (rows, cols))
    downstream = np.full(rows * cols, -1, dtype="int64")
    for code, (d_row, d_col) in GRASS_DIRECTIONS.items():
        selected = codes == code
        if valid is not None:
            selected = selected & valid
        if not selected.any():
            continue
        target_row = row_index + d_row
        target_col = col_index + d_col
        inside = ((target_row >= 0) & (target_row < rows)
                  & (target_col >= 0) & (target_col < cols))
        ok = selected & inside
        hit_rows, hit_cols = np.nonzero(ok)
        source = hit_rows * cols + hit_cols
        downstream[source] = target_row[ok] * cols + target_col[ok]
    return downstream


def upstream_lists(downstream, size):
    """Inverse adjacency in CSR form: (children, parents, starts, counts)."""
    source = np.nonzero(downstream >= 0)[0]
    target = downstream[source]
    order = np.argsort(target, kind="stable")
    source = source[order]
    target = target[order]
    counts = np.bincount(target, minlength=size)
    starts = np.zeros(size, dtype="int64")
    if size > 1:
        np.cumsum(counts[:-1], out=starts[1:])
    return source, target, starts, counts


def connected_upstream(downstream, outlet):
    """Cells that drain to ``outlet`` and their hop distance to it.

    Returns ``(connected, depth, levels)`` where ``levels[0]`` is the outlet
    itself and ``levels[d]`` holds the cells that are ``d`` D8 steps upstream
    of it. Because every cell has at most one downstream neighbour, the
    result is a tree and the levels are a topological order.
    """
    size = int(downstream.size)
    connected = np.zeros(size, dtype=bool)
    depth = np.full(size, -1, dtype="int64")
    levels = []
    if outlet < 0 or outlet >= size:
        return connected, depth, levels
    children, parents, starts, counts = upstream_lists(downstream, size)
    connected[outlet] = True
    depth[outlet] = 0
    levels.append(np.array([outlet], dtype="int64"))
    current = np.array([outlet], dtype="int64")
    level = 0
    while current.size:
        position = np.searchsorted(parents, current, side="left")
        span = counts[current]
        total = int(span.sum())
        if total == 0:
            break
        base = np.cumsum(span) - span
        index = np.repeat(position, span) + (np.arange(total) - np.repeat(base, span))
        nxt = children[index]
        nxt = nxt[~connected[nxt]]
        if nxt.size == 0:
            break
        level += 1
        connected[nxt] = True
        depth[nxt] = level
        levels.append(nxt)
        current = nxt
    return connected, depth, levels


def step_lengths(flowdir, dx, dy):
    """Length of the D8 step from every cell to its downstream neighbour.

    A diagonal step is ``sqrt(dx^2 + dy^2)``, a horizontal step ``dx`` and a
    vertical step ``dy``.
    """
    codes = direction_codes(flowdir)
    steps = np.zeros(flowdir.shape, dtype="float64")
    steps[np.isin(codes, (1, 3, 5, 7))] = math.hypot(dx, dy)
    steps[np.isin(codes, (2, 6))] = abs(dy)
    steps[np.isin(codes, (4, 8))] = abs(dx)
    return steps


def longest_path(flowdir, downstream, outlet, dx, dy):
    """Longest D8 path that ends in ``outlet``.

    The dynamic program runs over the topological order given by the levels:
    ``best[cell]`` is the length of the path from ``cell`` down to the outlet.
    The cell with the largest value is the headwater of the longest path.

    Returns a dict with ``path`` (flat cell indices, upstream first),
    ``length_m``, ``cells``, ``depth``, ``start`` and ``outlet``.
    """
    connected, depth, levels = connected_upstream(downstream, outlet)
    if not levels:
        return {"path": [], "length_m": 0.0, "cells": 0, "depth": 0,
                "start": -1, "outlet": int(outlet), "connected_cells": 0}
    size = int(downstream.size)
    steps = step_lengths(flowdir, dx, dy).ravel()
    best = np.zeros(size, dtype="float64")
    for level in levels[1:]:
        parent = downstream[level]
        ok = parent >= 0
        index = level[ok]
        if index.size:
            best[index] = steps[index] + best[parent[ok]]
    cells = np.concatenate(levels)
    start = int(cells[int(np.argmax(best[cells]))])
    path = []
    current = start
    guard = 0
    while current != -1 and guard <= size:
        path.append(int(current))
        if current == outlet:
            break
        current = int(downstream[current])
        guard += 1
    return {"path": path, "length_m": float(best[start]), "cells": len(path),
            "depth": int(depth[start]), "start": start, "outlet": int(outlet),
            "connected_cells": int(connected.sum())}


def path_directions(flowdir, path, dx, dy):
    """Check every step of ``path`` against the drainage raster.

    Returns ``(ok, mismatches)`` where ``mismatches`` lists the cells whose
    recorded direction differs from the step that was actually taken.
    """
    rows, cols = flowdir.shape
    mismatches = []
    for first, second in zip(path, path[1:]):
        row_a, col_a = divmod(first, cols)
        row_b, col_b = divmod(second, cols)
        expected = _code_for_offset(row_b - row_a, col_b - col_a)
        actual = int(abs(flowdir[row_a, col_a]))
        if expected is None or actual != expected:
            mismatches.append({"cell": first, "expected": expected, "actual": actual})
    return (not mismatches), mismatches


def _code_for_offset(d_row, d_col):
    for code, (r_off, c_off) in GRASS_DIRECTIONS.items():
        if (r_off, c_off) == (d_row, d_col):
            return code
    return None
