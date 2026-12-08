"""S03 出口核定: candidate stream cells for every bridge.

Runs inside the QGIS Python runtime.

The script only collects the facts: where the raw bridge point falls, which
stream cells lie within the snap radius and how much flow accumulates there.
The decision itself - use the manual snap as it is, otherwise take the
*nearest* stream cell and never the cell with the largest accumulation - is
applied by the backend so that the rule can be unit tested.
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

    grid = common.raster_meta(params["dem_hydro"])
    gt = grid["geotransform"]
    width, height = grid["width"], grid["height"]
    dx, dy = abs(gt[1]), abs(gt[5])

    stream, stream_nodata = common.nodata_mask(params["stream"])
    flowacc = common.band_array(params["flowacc"])
    if flowacc.dtype.kind == "f":
        flowacc = flowacc.astype("float64")

    snap_max = float(params.get("snap_max_m", 50.0))
    radius = int(np.ceil(snap_max / max(min(dx, dy), 1e-9)))

    def acc_at(row, col):
        value = float(flowacc[row, col])
        return int(abs(value)) if float(value).is_integer() else abs(value)

    results = []
    for bridge in params["bridges"]:
        item = {"bridge_id": bridge.get("bridge_id"), "acc_at_raw": None,
                "acc_at_manual": None, "cell_row": None, "cell_col": None,
                "inside_dem": False, "candidates": []}
        x = bridge.get("x")
        y = bridge.get("y")
        if x is None or y is None:
            results.append(item)
            continue
        x, y = float(x), float(y)
        cell = common.cell_index(gt, width, height, x, y)
        if cell is None:
            results.append(item)
            continue
        row, col = cell
        item.update({"cell_row": row, "cell_col": col, "inside_dem": True,
                     "acc_at_raw": acc_at(row, col)})

        manual_x, manual_y = bridge.get("x_snap"), bridge.get("y_snap")
        if manual_x is not None and manual_y is not None:
            manual_cell = common.cell_index(gt, width, height, float(manual_x), float(manual_y))
            if manual_cell is not None:
                item["acc_at_manual"] = acc_at(*manual_cell)
            item["manual_cell_row"], item["manual_cell_col"] = (
                manual_cell if manual_cell is not None else (None, None))
            results.append(item)
            continue

        # --- candidate stream cells around the raw point -------------------
        r0 = max(row - radius, 0)
        r1 = min(row + radius + 1, height)
        c0 = max(col - radius, 0)
        c1 = min(col + radius + 1, width)
        window = stream[r0:r1, c0:c1]
        rows_hit, cols_hit = np.nonzero(window)
        candidates = []
        for offset_row, offset_col in zip(rows_hit.tolist(), cols_hit.tolist()):
            hit_row, hit_col = r0 + offset_row, c0 + offset_col
            centre_x, centre_y = common.pixel_center(gt, hit_row, hit_col)
            distance = ((centre_x - x) ** 2 + (centre_y - y) ** 2) ** 0.5
            if distance > snap_max + 1e-9:
                continue
            candidates.append({"x": centre_x, "y": centre_y, "row": hit_row,
                               "col": hit_col, "distance_m": distance,
                               "acc": acc_at(hit_row, hit_col)})
        candidates.sort(key=lambda entry: (entry["distance_m"], entry["row"], entry["col"]))
        item["candidates"] = candidates

        # --- the nearest cell that collects water at all -------------------
        # It is reported when no river-network cell was found, because it
        # tells the reviewer whether the threshold is too coarse for this
        # bridge instead of leaving the reason empty.
        wide = max(radius * 4, 40)
        wr0, wr1 = max(row - wide, 0), min(row + wide + 1, height)
        wc0, wc1 = max(col - wide, 0), min(col + wide + 1, width)
        best = None
        for offset_row, offset_col in zip(*np.nonzero(np.abs(flowacc[wr0:wr1, wc0:wc1]) >= 1)):
            hit_row, hit_col = wr0 + int(offset_row), wc0 + int(offset_col)
            centre_x, centre_y = common.pixel_center(gt, hit_row, hit_col)
            distance = ((centre_x - x) ** 2 + (centre_y - y) ** 2) ** 0.5
            if best is None or distance < best["distance_m"]:
                best = {"x": centre_x, "y": centre_y, "row": hit_row, "col": hit_col,
                        "distance_m": distance, "acc": acc_at(hit_row, hit_col)}
        item["nearest_accumulating"] = best
        results.append(item)

    common.finish(params, {"bridges": results, "snap_max_m": snap_max,
                                 "cell_size": [dx, dy]})


if __name__ == "__main__":
    main()
