"""Synthetic DEM and bridge table for the smoke test of the GIS stages.

The terrain is built from an analytic valley network. Every tree has a main
stem and the tributaries that *join* it, so the drainage is dendritic: the flow
accumulation grows continuously towards the outlet instead of splitting up into
distributaries.

The elevation of a cell is the minimum over all channel segments of

    cross_slope * max(0, perpendicular distance - notch_width)
    + notch profile of the distance
    + lateral tilt * perpendicular distance
    + along_slope * (total chainage - chainage of the nearest point)

The minimum keeps the surface continuous where two channels meet. The chainage
of the nearest point makes the floor of a channel drop steadily downstream, and
the flat bottom of the notch keeps the channel wide enough that the D8 steps
of a diagonal channel do not fall into a pit.

The NumPy part lives here so that it can be unit tested without QGIS; the
GeoTIFF itself is written by ``scripts/make_dem.py`` in the QGIS runtime,
because the backend Python has no GDAL. The bridge positions are taken from the
drainage that GRASS itself produces (``scripts/drainage_probe.py``), so the
test case uses exactly the same flow accumulation as the pipeline.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np

BRIDGE_HEADER = ("bridge_id", "hms_name", "x", "y", "crs", "active", "outlet_role",
                 "river", "chainage", "x_snap", "y_snap", "review_status", "reason")

#: The stream network of the pipeline starts at this accumulation (0.02 km2 on
#: a 5 m grid are 800 cells).
STREAM_ACC_CELLS = 800

#: The upstream area of a bridge has to lie in this band (0.05 - 2 km2).
MIN_BRIDGE_ACC = 2000
MAX_BRIDGE_ACC = 80000


def _value_noise(rng, rows, cols, cells, amplitude):
    """Smooth random field with the given amplitude."""
    coarse = rng.random((cells + 1, cells + 1))
    field = _upsample_bilinear(coarse, rows, cols)
    return (field - 0.5) * 2.0 * amplitude


def _upsample_bilinear(coarse, out_rows, out_cols):
    """Bilinear upsampling of a coarse grid."""
    cr, cc = coarse.shape
    yi = np.linspace(0, cr - 1, out_rows)
    xi = np.linspace(0, cc - 1, out_cols)
    y0 = np.floor(yi).astype(int)
    x0 = np.floor(xi).astype(int)
    y1 = np.minimum(y0 + 1, cr - 1)
    x1 = np.minimum(x0 + 1, cc - 1)
    wy = (yi - y0)[:, None]
    wx = (xi - x0)[None, :]
    top = coarse[y0][:, x0] * (1 - wx) + coarse[y0][:, x1] * wx
    bottom = coarse[y1][:, x0] * (1 - wx) + coarse[y1][:, x1] * wx
    return top * (1 - wy) + bottom * wy


# --------------------------------------------------------------------- network
def _inside(extent, x, y, margin=0.0):
    """Is the point inside the extent, with a margin?"""
    xmin, xmax, ymin, ymax = extent
    return (xmin + margin <= x <= xmax - margin
            and ymin + margin <= y <= ymax - margin)


def _grow_tributary(rng, x, y, angle, length, chain_end, depth, extent, segments):
    """One tributary that joins the network at ``(x, y)``.

    The tributary runs *upstream* from the junction, so its chainage decreases
    along its length; ``chain_end`` is the chainage of the junction itself.
    """
    x1 = x + length * math.cos(angle)
    y1 = y + length * math.sin(angle)
    if not _inside(extent, x1, y1, margin=40.0):
        return
    segments.append((x, y, x1, y1, chain_end))
    if depth <= 0:
        return
    for sign in (-1.0, 1.0):
        _grow_tributary(rng, x1, y1, angle + sign * rng.uniform(0.55, 1.05),
                        length * rng.uniform(0.55, 0.75), chain_end - length,
                        depth - 1, extent, segments)


def _build_tree(rng, head, direction, trunk_length, trunk_segments, extent, depth):
    """One dendritic tree: a main stem and the tributaries that join it.

    Returns the segment list and the trunk points. A segment is
    ``(x0, y0, x1, y1, chainage_at_x1)``; the chainage grows downstream and is
    measured from the head of the tree.
    """
    trunk = [head]
    angle = direction
    x, y = head
    length = trunk_length
    for _ in range(trunk_segments):
        angle += rng.uniform(-0.12, 0.12)
        x += length * math.cos(angle)
        y += length * math.sin(angle)
        if not _inside(extent, x, y, margin=60.0):
            break
        trunk.append((x, y))
        length *= 0.85
    if len(trunk) < 2:
        return [], trunk

    chainage = [0.0]
    for first, second in zip(trunk, trunk[1:]):
        chainage.append(chainage[-1] + math.hypot(second[0] - first[0],
                                                  second[1] - first[1]))
    segments = []
    for index, (first, second) in enumerate(zip(trunk, trunk[1:])):
        segments.append((first[0], first[1], second[0], second[1], chainage[index + 1]))

    # The tributaries join the stem at its nodes and run upstream from there.
    for index in range(len(trunk) - 1):
        node = trunk[index + 1]
        previous = trunk[index]
        stem_angle = math.atan2(node[1] - previous[1], node[0] - previous[0])
        segment_length = math.hypot(node[0] - previous[0], node[1] - previous[1])
        for sign in (-1.0, 1.0):
            _grow_tributary(rng, node[0], node[1],
                            stem_angle + math.pi + sign * rng.uniform(0.45, 0.95),
                            segment_length * rng.uniform(0.7, 0.95),
                            chainage[index + 1], depth, extent, segments)
    return segments, trunk


def _network_elevation(grid_x, grid_y, segments, total_chainage, cross_slope,
                       along_slope, notch_depth, notch_width, flat_half, tilt):
    """Elevation of the valley network.

    The value of a segment is the elevation of its valley at the point of the
    cell; the minimum over all segments is continuous, also where two channels
    meet.
    """
    best = np.full(grid_x.shape, np.inf, dtype="float64")
    for x0, y0, x1, y1, chain_end in segments:
        dx, dy = x1 - x0, y1 - y0
        seg_length = math.hypot(dx, dy)
        if seg_length <= 0:
            continue
        ux, uy = dx / seg_length, dy / seg_length
        t = np.clip((grid_x - x0) * ux + (grid_y - y0) * uy, 0.0, seg_length)
        px = x0 + t * ux
        py = y0 + t * uy
        perp = np.hypot(grid_x - px, grid_y - py)
        # the notch: a flat bottom of half width flat_half, then a groove that
        # rises to the valley wall
        groove = -notch_depth * np.maximum(
            0.0, 1.0 - np.maximum(0.0, perp - flat_half) / max(notch_width - flat_half, 1e-9))
        walls = cross_slope * np.maximum(0.0, perp - notch_width)
        chain = chain_end - (seg_length - t)
        value = walls + groove + tilt * perp + along_slope * (total_chainage - chain)
        np.minimum(best, value, out=best)
    return best


def build_surface(cells=500, pixel_size=5.0, origin=(500000.0, 4800000.0),
                  crs="EPSG:32633", seed=20261206, base_elevation=600.0,
                  cross_slope=0.10, along_slope=0.03, notch_depth=2.0,
                  notch_width=15.0, flat_half=7.5, tilt=0.005, noise_amp=0.01,
                  rim_height=40.0, rim_width=160.0):
    """Build the synthetic DEM.

    Returns a dict with the surface, the grid description, the channel
    segments of both catchments and the two outlet points.
    """
    rng = np.random.default_rng(seed)
    rows = cols = int(cells)
    origin_x, origin_y = origin
    width = cols * pixel_size
    height = rows * pixel_size
    extent = (origin_x, origin_x + width, origin_y - height, origin_y)

    # Two trees in the northern and the southern half. They drain in different
    # directions, so they can never merge into one river and their catchments
    # stay disjoint.
    segments_a, trunk_a = _build_tree(
        rng, (origin_x + 0.06 * width, origin_y - 0.82 * height),
        math.radians(-12.0), 0.28 * width, 4, extent, depth=2)
    segments_b, trunk_b = _build_tree(
        rng, (origin_x + 0.06 * width, origin_y - 0.18 * height),
        math.radians(12.0), 0.28 * width, 4, extent, depth=2)
    segments = segments_a + segments_b

    xx = origin_x + (np.arange(cols) + 0.5) * pixel_size
    yy = origin_y - (np.arange(rows) + 0.5) * pixel_size
    grid_x, grid_y = np.meshgrid(xx, yy)

    total_chainage = max((segment[4] for segment in segments), default=0.0)
    valley = _network_elevation(grid_x, grid_y, segments, total_chainage,
                                cross_slope, along_slope, notch_depth,
                                notch_width, flat_half, tilt)

    # A rim at the border of the DEM: the outer strip drains out of the
    # analysis domain instead of into the valleys, so the catchments do not
    # reach the edge of the raster. The rim also dams the last metres of a
    # stem, so the bridge positions are taken from the flow accumulation and
    # never from the end of the stem.
    edge = np.minimum(np.minimum(grid_x - origin_x, origin_x + width - grid_x),
                      np.minimum(grid_y - (origin_y - height), origin_y - grid_y))
    rim = rim_height * np.maximum(0.0, 1.0 - edge / rim_width) ** 2

    noise = _value_noise(rng, rows, cols, 80, noise_amp)
    surface = base_elevation + valley + rim + noise

    return {
        "surface": surface,
        "origin": [origin_x, origin_y],
        "pixel_size": [pixel_size, pixel_size],
        "crs": crs,
        "extent": list(extent),
        "channels_a": [list(segment) for segment in segments_a],
        "channels_b": [list(segment) for segment in segments_b],
        "outlet_a": list(trunk_a[-1]) if trunk_a else [],
        "outlet_b": list(trunk_b[-1]) if trunk_b else [],
        "cross_slope": cross_slope,
        "along_slope": along_slope,
        "noise_amp": noise_amp,
        "seed": seed,
    }


# ------------------------------------------------------------------- D8 tools
def d8_flow_direction(dem):
    """D8 flow direction of a digital elevation model (GRASS encoding).

    The neighbour with the lowest elevation wins; ties are broken by the
    direction code so that the result is reproducible.
    """
    offsets = {1: (-1, 1), 2: (-1, 0), 3: (-1, -1), 4: (0, -1),
               5: (1, -1), 6: (1, 0), 7: (1, 1), 8: (0, 1)}
    rows, cols = dem.shape
    flowdir = np.zeros((rows, cols), dtype="int32")
    best = dem.astype("float64").copy()
    for code in sorted(offsets):
        d_row, d_col = offsets[code]
        # the neighbour of (row, col) is (row + d_row, col + d_col); the target
        # window is clipped so that the source window has the same length
        r0, r1 = max(0, -d_row), min(rows, rows - d_row)
        c0, c1 = max(0, -d_col), min(cols, cols - d_col)
        shifted = np.full((rows, cols), np.inf, dtype="float64")
        shifted[r0:r1, c0:c1] = dem[r0 + d_row:r1 + d_row, c0 + d_col:c1 + d_col]
        lower = shifted < best
        flowdir[lower] = code
        best[lower] = shifted[lower]
    return flowdir


def flow_accumulation(dem):
    """D8 flow accumulation (number of cells draining through each cell).

    The cells are processed from the lowest to the highest elevation, so a
    cell always adds its accumulation to a neighbour that was already
    processed.
    """
    from .scripts.d8path import downstream_index
    flowdir = d8_flow_direction(dem)
    downstream = downstream_index(flowdir, valid=np.isfinite(dem))
    # The accumulation travels downstream, so the highest cells - the sources -
    # have to be handled first: a cell only passes on its total once all of
    # its upstream cells have contributed.
    order = np.argsort(-dem.astype("float64").ravel(), kind="stable")
    accumulation = np.ones(downstream.size, dtype="int64")
    for index in order:
        parent = downstream[index]
        if parent >= 0:
            accumulation[parent] += accumulation[index]
    return flowdir, accumulation.reshape(dem.shape)


# -------------------------------------------------------------- bridge choice
def _cell_centre(surface, row, col):
    """Map coordinates of the centre of a cell."""
    pixel = surface["pixel_size"][0]
    origin_x, origin_y = surface["origin"]
    return (origin_x + (col + 0.5) * pixel, origin_y - (row + 0.5) * pixel)


def _nearest_stream(surface, stream, x, y, radius_cells):
    """The stream cell closest to a map point and its distance."""
    pixel = surface["pixel_size"][0]
    origin_x, origin_y = surface["origin"]
    rows, cols = stream.shape
    col = int((x - origin_x) // pixel)
    row = int((origin_y - y) // pixel)
    best = None
    for r in range(max(row - radius_cells, 0), min(row + radius_cells + 1, rows)):
        for c in range(max(col - radius_cells, 0), min(col + radius_cells + 1, cols)):
            if not stream[r, c]:
                continue
            centre_x, centre_y = _cell_centre(surface, r, c)
            distance = math.hypot(centre_x - x, centre_y - y)
            if best is None or distance < best["distance_m"]:
                best = {"row": r, "col": c, "distance_m": distance,
                        "x": centre_x, "y": centre_y}
    return best


def _terminal_cell(downstream, index, size):
    """The last cell of the flow path that starts in ``index``."""
    current = int(index)
    for _ in range(size):
        parent = int(downstream[current])
        if parent < 0:
            break
        current = parent
    return current


def _pick_pair(downstream, candidates, size, stream_acc):
    """Two candidates whose basins are disjoint.

    The candidates are grouped by the last cell of their flow path: two cells
    of different groups can never be on the same flow path, so their basins do
    not overlap. The disjointness is checked afterwards with the upstream
    trees of the D8 drainage.
    """
    from .scripts.d8path import connected_upstream

    groups = {}
    for index in candidates:
        terminal = _terminal_cell(downstream, index, size)
        groups.setdefault(terminal, []).append(index)

    ordered = sorted(groups.items(), key=lambda item: -len(item[1]))
    for first_group in ordered[:4]:
        for second_group in ordered[:4]:
            if first_group[0] == second_group[0]:
                continue
            for first in first_group[1][:6]:
                for second in second_group[1][:6]:
                    if _basins_disjoint(downstream, first, second, size):
                        return first, second
    return None, None


def _basins_disjoint(downstream, first, second, size):
    """Do the two basins share a cell?"""
    from .scripts.d8path import connected_upstream
    first_set, _, _ = connected_upstream(downstream, first)
    second_set, _, _ = connected_upstream(downstream, second)
    return not bool((first_set & second_set).any())


def build_bridges(surface, accumulation=None, flowdir=None,
                  min_acc=MIN_BRIDGE_ACC, max_acc=MAX_BRIDGE_ACC,
                  stream_acc=STREAM_ACC_CELLS, snap_max_m=50.0):
    """Two bridges, placed with the flow accumulation of the surface.

    ``B1`` has no manual snap and is placed off the channel, so the module has
    to snap it to the nearest river-network cell. ``B2`` carries a manually
    confirmed outlet that sits on a river-network cell, and its raw point is a
    little off, so the recorded offset is not zero.

    The positions are taken from the D8 network of the surface itself and not
    from the analytic channel line: the D8 main channel meanders inside the
    valley floor and is not identical to the line that was used to build the
    terrain. When no accumulation is given, the NumPy D8 of the surface is
    used - the pipeline always passes the accumulation of GRASS.
    """
    from .scripts.d8path import downstream_index

    if accumulation is None or flowdir is None:
        flowdir, accumulation = flow_accumulation(surface["surface"])
    rows, cols = accumulation.shape
    acc = np.abs(accumulation.astype("float64"))
    stream = acc >= float(stream_acc)
    downstream = downstream_index(flowdir, valid=np.isfinite(surface["surface"]))
    size = rows * cols

    rows_hit, cols_hit = np.nonzero(stream)
    values = acc[rows_hit, cols_hit]
    wanted = (values >= float(min_acc)) & (values <= float(max_acc))
    candidates = [int(r) * cols + int(c)
                  for r, c, keep in zip(rows_hit.tolist(), cols_hit.tolist(),
                                        wanted.tolist()) if keep]
    if len(candidates) < 2:
        raise RuntimeError("合成 DEM 中找不到满足累积条件的河网像元")

    first, second = _pick_pair(downstream, candidates, size, stream_acc)
    if first is None:
        raise RuntimeError("合成 DEM 中找不到两个互不重叠的汇水系统")

    picks = []
    for index in (first, second):
        row, col = divmod(index, cols)
        centre_x, centre_y = _cell_centre(surface, row, col)
        picks.append({"row": row, "col": col, "x": centre_x, "y": centre_y,
                      "acc": int(round(float(acc[row, col])))})

    # B1: the raw point lies 35 m away from the channel, the module has to
    # snap it back to the nearest river-network cell.
    pick_b1 = picks[0]
    raw_b1 = None
    for radius in (35.0, 30.0, 25.0, 40.0):
        for step in range(24):
            angle = 2.0 * math.pi * step / 24.0
            probe = (pick_b1["x"] + radius * math.cos(angle),
                     pick_b1["y"] + radius * math.sin(angle))
            nearest = _nearest_stream(surface, stream, probe[0], probe[1],
                                      int(snap_max_m / surface["pixel_size"][0]) + 2)
            if nearest is None or nearest["distance_m"] > snap_max_m:
                continue
            if nearest["row"] == pick_b1["row"] and nearest["col"] == pick_b1["col"]:
                raw_b1 = probe
                break
        if raw_b1 is not None:
            break
    if raw_b1 is None:
        raise RuntimeError("合成 DEM 中找不到可以自动吸附的桥位")

    # B2: the manual outlet sits on the channel, the raw point is 10 m away.
    pick_b2 = picks[1]
    raw_b2 = (pick_b2["x"] - 7.0, pick_b2["y"] + 7.0)

    return [
        {"bridge_id": "B1", "hms_name": "S_B1", "x": raw_b1[0], "y": raw_b1[1],
         "crs": surface["crs"], "active": 1, "outlet_role": "tributary", "river": "ChannelA",
         "chainage": "", "x_snap": "", "y_snap": "",
         "review_status": "pending", "reason": "",
         "_expected_acc": pick_b1["acc"]},
        {"bridge_id": "B2", "hms_name": "S_B2", "x": raw_b2[0], "y": raw_b2[1],
         "crs": surface["crs"], "active": 1, "outlet_role": "tributary", "river": "ChannelB",
         "chainage": "", "x_snap": pick_b2["x"], "y_snap": pick_b2["y"],
         "review_status": "pending", "reason": "人工核定出口",
         "_expected_acc": pick_b2["acc"]},
    ]


def write_bridges_csv(path, bridges):
    """Write the bridge table in the contract format."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(BRIDGE_HEADER), extrasaction="ignore")
        writer.writeheader()
        for row in bridges:
            writer.writerow({key: row.get(key, "") for key in BRIDGE_HEADER})
    return target


def create_synthetic_dem(destination, runner, cells=500, pixel_size=5.0,
                         origin=(500000.0, 4800000.0), crs="EPSG:32633", seed=20261206,
                         filename="dem_synthetic.tif", bridges_filename="bridges_synthetic.csv",
                         threshold_km2=0.02):
    """Write the synthetic DEM and the bridge table into ``destination``.

    ``runner`` is a :class:`~backend.famidas.hydro.gis.runner.QgisRunner`; the
    GeoTIFF is produced in the QGIS runtime because the backend has no GDAL.
    The bridge positions are taken from the drainage of GRASS - the same
    algorithm that the pipeline uses in S02 - so that the test case never
    mixes two different flow accumulations.
    """
    from .stages import threshold_cells

    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    surface = build_surface(cells=cells, pixel_size=pixel_size, origin=origin,
                             crs=crs, seed=seed)
    surface_path = target / "surface.npy"
    np.save(surface_path, surface["surface"])

    dem_path = target / filename
    runner.run_script("make_dem.py", {
        "surface_npy": str(surface_path),
        "output": str(dem_path),
        "origin": surface["origin"],
        "pixel_size": surface["pixel_size"],
        "crs": crs,
        "nodata": -9999.0,
    })

    # The drainage of this very DEM, produced by the same algorithm as S02.
    probe_dir = target / "_probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    cells_needed = threshold_cells(threshold_km2, pixel_size, pixel_size)
    runner.run_script("drainage_probe.py", {
        "elevation": str(dem_path),
        "threshold_cells": cells_needed,
        "memory_mb": 300,
        "outputs": {
            "flowacc": str(probe_dir / "flowacc.tif"),
            "flowdir": str(probe_dir / "flowdir.tif"),
            "stream": str(probe_dir / "stream.tif"),
        },
        "flowacc_npy": str(probe_dir / "flowacc.npy"),
        "flowdir_npy": str(probe_dir / "flowdir.npy"),
    })
    accumulation = np.load(probe_dir / "flowacc.npy")
    flowdir = np.load(probe_dir / "flowdir.npy")

    bridges = build_bridges(surface, accumulation, flowdir,
                            stream_acc=cells_needed)
    bridges_path = target / bridges_filename
    write_bridges_csv(bridges_path, bridges)
    return {"dem": dem_path, "bridges": bridges_path, "surface": surface,
            "bridge_rows": bridges}
