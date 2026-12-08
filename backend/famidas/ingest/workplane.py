"""Local work plane to global coordinates.

A member in 方案设计师 is described along a control line that lives in a work
plane. Two kinds of plane occur in the exports:

* the planar work plane, where the origin is the global origin and the curve
  points are already global coordinates. This is what the superstructure
  uses, and it needs no transformation;
* the custom work plane, where the origin is not zero and the curve points
  are local coordinates in the basis (XAxis, YAxis). This is what the
  abutments and the piers use, and it is why a member of the substructure
  cannot be read with the superstructure reader.

The transformation is the affine map

    P = origin + u * XAxis + v * YAxis

where (u, v) are the local coordinates of the curve point. A degenerate basis,
which occurs when the source leaves one axis at zero, is reported rather than
guessed, because the two reasonable reconstructions differ by a measurable
amount.
"""
from __future__ import annotations

import math


def _vector(raw):
    if not isinstance(raw, dict):
        return None
    try:
        return (float(raw.get("X", 0.0)), float(raw.get("Y", 0.0)), float(raw.get("Z", 0.0)))
    except (TypeError, ValueError):
        return None


def is_custom_plane(line):
    """Whether a control line uses a custom work plane."""
    plane = line.get("pl2D", {}) or {}
    if str(plane.get("workPlane", "")).strip() not in ("自定义工作面",):
        return False
    origin = _vector(plane.get("origin"))
    return bool(origin) and any(abs(value) > 1e-9 for value in origin)


def plane_basis(line):
    """Return (origin, x_axis, y_axis) of a control line, or None."""
    plane = line.get("pl2D", {}) or {}
    origin = _vector(plane.get("origin")) or (0.0, 0.0, 0.0)
    x_axis = _vector(plane.get("XAxis"))
    y_axis = _vector(plane.get("YAxis"))
    return origin, x_axis, y_axis


def degenerate_axis(line):
    """Name the axis that is missing from a custom plane, if any.

    A zero axis leaves the transformation underdetermined. The caller has to
    decide how to rebuild it, and the choice changes the geometry, so the
    situation is reported instead of being resolved silently.
    """
    _, x_axis, y_axis = plane_basis(line)
    if x_axis is None or y_axis is None:
        return "both"
    if all(abs(v) < 1e-12 for v in x_axis):
        return "X"
    if all(abs(v) < 1e-12 for v in y_axis):
        return "Y"
    return None


def to_global(line, u, v):
    """Map a local curve point (u, v) to global coordinates.

    The Z component of the curve point is ignored: the custom plane is two
    dimensional and the curve points carry no third coordinate.
    """
    origin, x_axis, y_axis = plane_basis(line)
    if x_axis is None or y_axis is None:
        raise ValueError(f"控制线 {line.get('name')} 缺少工作面基向量")
    return tuple(origin[i] + u * x_axis[i] + v * y_axis[i] for i in range(3))


def rebuild_axis(x_axis, y_axis, missing):
    """Rebuild a degenerate axis from the other one.

    The custom plane is a plane, so the missing axis is taken perpendicular
    to the one that is present. For a vertical member the horizontal
    direction is used, which keeps the plane horizontal.
    """
    present = y_axis if missing == "X" else x_axis
    if present is None:
        return None
    # A vertical axis gives a horizontal plane; the perpendicular is then
    # the horizontal direction that keeps the plane level.
    if abs(present[2]) > 0.9:
        return (1.0, 0.0, 0.0) if missing == "X" else (0.0, 1.0, 0.0)
    # Otherwise rotate the horizontal projection by ninety degrees.
    if missing == "X":
        return (-present[1], present[0], 0.0)
    return (-present[1], present[0], 0.0)


def interpolate(line):
    """Return a function mapping a station along the line to global points.

    The curve is a polyline of straight segments; the station is the
    accumulated length along it. A custom plane is transformed to global
    coordinates first.
    """
    plane = line.get("pl2D", {}) or {}
    points, distances = [], []
    custom = is_custom_plane(line)
    missing = degenerate_axis(line) if custom else None
    x_axis, y_axis = plane_basis(line)[1:]
    if missing in ("X", "Y"):
        rebuilt = rebuild_axis(x_axis, y_axis, missing)
        if missing == "X":
            x_axis = rebuilt
        else:
            y_axis = rebuilt
    for raw in plane.get("Curve", []) or []:
        if raw.get("type") not in (None, "", "直线"):
            raise ValueError(f"控制线 {line.get('name')} 含非直线段")
        u = float(raw.get("X", 0.0))
        v = float(raw.get("Y", 0.0))
        if custom:
            origin = _vector(plane.get("origin")) or (0.0, 0.0, 0.0)
            point = tuple(origin[i] + u * x_axis[i] + v * y_axis[i] for i in range(3))
        else:
            point = (float(raw.get("X", 0.0)), float(raw.get("Y", 0.0)), float(raw.get("Z", 0.0)))
        if points:
            step = math.dist(point, points[-1])
            if step < 1e-12:
                continue
            distances.append(distances[-1] + step)
        else:
            distances.append(0.0)
        points.append(point)
    if len(points) < 2:
        raise ValueError(f"控制线 {line.get('name')} 至少需要两个不同点")

    def at(station):
        # The source stores the node station and the curve length with
        # different rounding, so the tolerance has to absorb a millimetre.
        tolerance = max(1e-3, distances[-1] * 1e-6)
        if station < -tolerance or station > distances[-1] + tolerance:
            raise ValueError(f"里程 {station} 超出控制线 {line.get('name')} 实长 "
                             f"{distances[-1]:.4f} m")
        station = min(distances[-1], max(0.0, station))
        index = min(len(distances) - 2, max(0, _bisect(distances, station) - 1))
        span = distances[index + 1] - distances[index]
        ratio = (station - distances[index]) / span
        return [a + (b - a) * ratio for a, b in zip(points[index], points[index + 1])]

    at.length = distances[-1]
    at.degenerate = missing
    return at


def _bisect(values, target):
    low, high = 0, len(values)
    while low < high:
        middle = (low + high) // 2
        if values[middle] < target:
            low = middle + 1
        else:
            high = middle
    return low
