"""Fibre model of a reinforced concrete section.

This kernel is the shared engine behind every section check in the workbench:
flexure, axial-bending interaction, shear, punching and serviceability all
read the same strain-compatible description of the section.

Geometry is described in metres with `z` upwards, matching the coordinates
already used by the designer import and by the finite element builder. The
concrete domain may be an arbitrary set of closed polygons with voids, so a
box girder, a rectangular pier and a hollow circular shaft all use one code
path.

Strain compatibility is the single assumption behind everything here: a plane
section stays plane, the steel and the concrete share the strain at their
level, and equilibrium is enforced by integrating the fibre stresses.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .units import finite, positive


@dataclass(frozen=True)
class SteelLayer:
    """A group of reinforcement bars sharing a depth and a grade."""

    area_mm2: float
    z_m: float
    fyk_mpa: float
    name: str = ""
    #: Bending axis the layer resists; used only for reporting.
    face: str = ""

    @property
    def fyd_mpa(self):
        return self.fyk_mpa / 1.15


@dataclass(frozen=True)
class TendonLayer:
    """A prestressing tendon layer, reported separately from passive steel."""

    area_mm2: float
    z_m: float
    fpk_mpa: float
    name: str = ""
    #: Stress after losses, in MPa; negative means compression in the tendon.
    sigma_mpa: float = 0.0


@dataclass
class Section:
    """A reinforced concrete section ready for fibre analysis."""

    name: str
    #: Concrete polygons; each is {"points": [(y, z), ...], "hole": bool}.
    rings: list
    #: Concrete properties.
    fck_mpa: float
    fcd_mpa: float
    ec_mpa: float
    #: Reinforcement.
    steel: list = field(default_factory=list)
    tendons: list = field(default_factory=list)
    #: Optional design limits.
    v_min_mpa: float = 0.4
    alpha_cc: float = 0.85

    # -- geometry ---------------------------------------------------------
    def bounds(self):
        """Return (y_min, y_max, z_min, z_max) of the concrete outline."""
        ys, zs = [], []
        for ring in self.rings:
            for y, z in ring["points"]:
                ys.append(y)
                zs.append(z)
        if not ys:
            raise ValueError(f"截面 {self.name} 没有混凝土轮廓")
        return min(ys), max(ys), min(zs), max(zs)

    def area_m2(self):
        """Net concrete area, outer rings less voids."""
        total = 0.0
        for ring in self.rings:
            pts = ring["points"]
            if len(pts) < 3:
                continue
            cross = 0.0
            for (y1, z1), (y2, z2) in zip(pts, pts[1:] + pts[:1]):
                cross += y1 * z2 - y2 * z1
            area = abs(cross) / 2.0
            total += -area if ring.get("hole") else area
        return total

    def centroid_z(self):
        """Height of the concrete centroid above the section base."""
        moment = 0.0
        area = 0.0
        for ring in self.rings:
            pts = ring["points"]
            if len(pts) < 3:
                continue
            cross = moment_z = 0.0
            for (y1, z1), (y2, z2) in zip(pts, pts[1:] + pts[:1]):
                c = y1 * z2 - y2 * z1
                cross += c / 2.0
                moment_z += c * (z1 + z2) / 6.0
            if abs(cross) < 1e-12:
                continue
            sign = -1.0 if ring.get("hole") else 1.0
            area += sign * cross
            moment += sign * moment_z
        if abs(area) < 1e-12:
            raise ValueError(f"截面 {self.name} 面积为零")
        return moment / area


def concrete_stress(epsilon, fcd_mpa, alpha_cc, limit_strain=0.0035):
    """Concrete stress from the recommended rectangular stress block.

    The block spans a depth `lambda * x` with a uniform intensity
    `alpha_cc * fcd`, matching EN 1992-1-1 3.1.7 (1). Tension is ignored.

    The sign follows the strain: compression is negative and tension is
    positive, so the concrete and the steel contributions add up directly
    without a separate sign convention.
    """
    if epsilon >= 0:
        return 0.0
    return -alpha_cc * fcd_mpa


def steel_stress(epsilon, fyd_mpa, es_mpa=200000.0, limit_strain=0.07):
    """Elastoplastic steel stress, tension and compression alike.

    The elastic branch is cut off at the design yield stress, so a bar beyond
    yield carries `fyd` rather than the elastic product `epsilon * Es`.
    """
    elastic = epsilon * es_mpa
    if abs(elastic) > fyd_mpa:
        return math.copysign(fyd_mpa, epsilon)
    return elastic


def steel_capacity(epsilon, fyk_mpa, es_mpa=200000.0, limit_strain=0.07):
    """Design stress of a bar, reduced by the partial factor."""
    return steel_stress(epsilon, fyk_mpa / 1.15, es_mpa, limit_strain)


def integrate_fibres(section, epsilon_at, step_m=0.01, include_tendons=False):
    """Integrate the section under a linear strain field.

    `epsilon_at` maps a height to a strain through the affine field
    `epsilon = epsilon0 + kappa * (z - z_ref)`. The function returns the axial
    force and the moment about the reference height, both in kN and kN·m when
    the section is given in metres and megapascals.

    The concrete is integrated by slicing the outline into horizontal bands so
    that voids are respected exactly.
    """
    y_min, y_max, z_min, z_max = section.bounds()
    if z_max - z_min < 1e-9:
        raise ValueError("截面高度为零")
    bands = max(2, int(math.ceil((z_max - z_min) / step_m)))
    dz = (z_max - z_min) / bands
    force = 0.0
    moment = 0.0
    for index in range(bands):
        z_low = z_min + index * dz
        z_high = z_low + dz
        z_mid = 0.5 * (z_low + z_high)
        width = _width_at(section, z_mid)
        if width <= 0:
            continue
        area = width * dz
        strain = epsilon_at(z_mid)
        stress = concrete_stress(strain, section.fcd_mpa, section.alpha_cc)
        if stress == 0:
            continue
        contribution = stress * area * 1000.0  # MPa · m² → kN
        force += contribution
        moment += contribution * z_mid
    for layer in section.steel:
        strain = epsilon_at(layer.z_m)
        stress = steel_capacity(strain, layer.fyk_mpa)
        # MPa · mm² = N, so 1e-3 converts to kN.
        contribution = stress * layer.area_mm2 / 1e3
        force += contribution
        moment += contribution * layer.z_m
    if include_tendons:
        for tendon in section.tendons:
            contribution = tendon.sigma_mpa * tendon.area_mm2 / 1e3
            force += contribution
            moment += contribution * tendon.z_m
    return force, moment


def _width_at(section, z):
    """Total concrete width at height `z`, counting voids as gaps."""
    total = 0.0
    for ring in section.rings:
        pts = ring["points"]
        if len(pts) < 3:
            continue
        ys = _crossings(pts, z)
        if len(ys) < 2:
            continue
        ys.sort()
        span = 0.0
        for index in range(0, len(ys) - 1, 2):
            span += ys[index + 1] - ys[index]
        # Outer rings add width, voids remove it.
        total += -span if ring.get("hole") else span
    return total


def _crossings(points, z):
    """Where the outline crosses the horizontal line at height `z`."""
    ys = []
    for (y1, z1), (y2, z2) in zip(points, points[1:] + points[:1]):
        if (z1 - z) * (z2 - z) < 0:
            ratio = (z - z1) / (z2 - z1)
            ys.append(y1 + ratio * (y2 - y1))
        elif abs(z1 - z) < 1e-12:
            ys.append(y1)
    return ys


@dataclass
class InteractionPoint:
    """One point of the axial-bending interaction envelope."""

    n_kN: float
    m_kNm: float
    x_m: float
    epsilon_top: float
    epsilon_bottom: float
    concrete_mpa: float = 0.0
    steel_mpa: float = 0.0


def interaction_curve(section, step_m=0.01, limit_strain=0.0035, include_tendons=True,
                      min_neutral_ratio=1e-4, max_neutral_ratio=0.999):
    """Build the axial-bending interaction curve by strain compatibility.

    For every trial position of the neutral axis the section is integrated
    and the resulting axial force and moment form one point of the envelope.
    The result is the classical convex envelope of the code: the resisting
    moment at a given axial force is the outermost point of the cloud.

    This replaces a stepped scan with a continuous sweep, which is what the
    reference calculation book does numerically but describes as an iterative
    root search.

    Compression is negative and tension is positive throughout. The sweep
    runs from pure bending, where the neutral axis sits inside the section,
    through to pure axial compression, where the whole section is in
    compression and the neutral axis has left the section below.
    """
    _, _, z_min, z_max = section.bounds()
    height = z_max - z_min
    points = []
    count = 400
    for index in range(count + 1):
        ratio = min_neutral_ratio + (max_neutral_ratio - min_neutral_ratio) * index / count
        x = ratio * height
        if x <= 1e-9:
            x = 1e-9
        if x >= height - 1e-9:
            x = height - 1e-9
        z_neutral = z_max - x
        # The top fibre reaches the limiting compressive strain, so the
        # curvature follows from the distance to the neutral axis.
        kappa = limit_strain / x

        def epsilon_at(z, z_neutral=z_neutral, kappa=kappa):
            # Above the neutral axis the fibre is in compression, which this
            # kernel writes as a negative strain.
            return -kappa * (z - z_neutral)

        force, moment = integrate_fibres(section, epsilon_at, step_m, include_tendons)
        top = epsilon_at(z_max)
        bottom = epsilon_at(z_min)
        points.append(InteractionPoint(force, moment, x, top, bottom))
    # Pure axial compression: the whole section is uniformly compressed.
    uniform = integrate_fibres(section, lambda z: -limit_strain, step_m, include_tendons)
    points.append(InteractionPoint(uniform[0], 0.0, height, -limit_strain, -limit_strain))
    return points


def envelope(points):
    """Reduce an interaction cloud to the resisting envelope.

    Two bounds are kept: the positive and the negative moment branch, each
    reduced to the outermost points by axial force. The result is what a
    designer reads off a diagram: for a given axial load, the moment the
    section can carry.
    """
    if not points:
        return {"positive": [], "negative": []}
    positive = _outer(points, key=lambda p: p.m_kNm)
    negative = _outer(points, key=lambda p: -p.m_kNm)
    return {"positive": positive, "negative": negative}


def _outer(points, key):
    """Keep the extreme point in each axial force band."""
    band = {}
    for point in points:
        key_axial = round(point.n_kN / 25.0)
        current = band.get(key_axial)
        if current is None or key(point) > key(current):
            band[key_axial] = point
    ordered = sorted(band.values(), key=lambda p: p.n_kN)
    return [{"n_kN": p.n_kN, "m_kNm": p.m_kNm, "x_m": p.x_m,
             "epsilon_top": p.epsilon_top, "epsilon_bottom": p.epsilon_bottom}
            for p in ordered]


def resisting_moment(points, axial_kN, branch="positive"):
    """Interpolate the resisting moment at a given axial force."""
    curve = envelope(points)[branch if branch in ("positive", "negative") else "positive"]
    if not curve:
        return None
    axial = axial_kN
    if axial <= curve[0]["n_kN"]:
        return curve[0]["m_kNm"]
    if axial >= curve[-1]["n_kN"]:
        return curve[-1]["m_kNm"]
    for left, right in zip(curve, curve[1:]):
        if left["n_kN"] <= axial <= right["n_kN"]:
            span = right["n_kN"] - left["n_kN"]
            if abs(span) < 1e-9:
                return max(left["m_kNm"], right["m_kNm"], key=abs)
            ratio = (axial - left["n_kN"]) / span
            return left["m_kNm"] + ratio * (right["m_kNm"] - left["m_kNm"])
    return None


def utilisation(points, axial_kN, moment_kNm):
    """Ratio of the applied moment to the resisting moment."""
    limit = resisting_moment(points, axial_kN, "positive" if moment_kNm >= 0 else "negative")
    if limit is None or abs(limit) < 1e-9:
        return None
    return abs(moment_kNm) / abs(limit)
