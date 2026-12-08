"""Bearing selection and stiffness for bridge supports.

The bearing is the hinge between the superstructure and the substructure, so
its stiffness decides how the two parts share the loads and how the horizontal
forces reach the piers. Three bearing families are covered:

* elastomeric bearings, where the horizontal stiffness follows the shear
  modulus of the rubber, K = G A / t, and the vertical stiffness follows the
  compression modulus, K = E_eff A / t;
* pot bearings, which slide almost freely horizontally and are modelled with
  a very low horizontal stiffness;
* guided and fixed sliding bearings, which constrain the horizontal movement
  in one direction only.

The design follows EN 1337 as it is applied in practice: the shear strain is
limited to 70 % of the failure strain, the horizontal displacement and the
rotation are checked against the permitted values, and the vertical stiffness
is taken from the tested compression modulus of the bearing rather than from a
generic value.
"""
from __future__ import annotations

import math

from ..core.formula import get
from ..core.provenance import Citation, Evidence
from ..core.units import finite, positive


#: Shear modulus of elastomeric bearings in kN/m², by rubber type.
SHEAR_MODULUS = {
    "GUMMI": 900.0,          # natural rubber, unreinforced
    "NEOPREN": 1500.0,       # chloroprene rubber
    "EPDM": 1000.0,
}

#: Compression modulus of laminated elastomeric bearings in kN/m².
COMPRESSION_MODULUS = {
    "NEOPREN": 500000.0,
    "EPDM": 400000.0,
}

#: Maximum shear strain as a fraction of the failure strain.
MAX_SHEAR_STRAIN = 0.7

#: The stiffness of a direction that the bearing holds, in kN/m.
#:
#: A fixed bearing is modelled by a very stiff link rather than by a rigid
#: constraint: the link keeps the load path of the bearing visible, and an
#: infinite stiffness could not be written into a JSON request in the first
#: place.
RIGID_STIFFNESS = 1.0e6


def elastomeric_stiffness(area_m2, rubber_thickness_m, shear_modulus_kN_m2=900.0,
                          compression_modulus_kN_m2=500000.0):
    """Stiffness of an elastomeric bearing.

    The horizontal stiffness is K_h = G A / t, the vertical stiffness is
    K_v = E_eff A / t. Both act in the direction of the deformation.

    Returns the stiffness in kN/m and the evidence for the assumption.
    """
    area = positive(area_m2, "支座有效承压面积")
    thickness = positive(rubber_thickness_m, "橡胶层总厚度")
    g = positive(shear_modulus_kN_m2, "剪切模量 G")
    e_eff = positive(compression_modulus_kN_m2, "压缩模量 E_eff")
    evidence = Evidence()
    evidence.add(Citation("EN 1337-3", "5.2", "弹性支座剪切与压缩变形",
                           source="工程通用做法；EN 1337 原文不在本地规范目录",
                           verified=False,
                           note="K = G A / t 与 K = E_eff A / t 为长期工程公式，"
                                "试验模量须由支座厂家提供"))
    k_horizontal = g * area / thickness
    k_vertical = e_eff * area / thickness
    return {
        "k_horizontal_kN_m": k_horizontal,
        "k_vertical_kN_m": k_vertical,
        "area_m2": area,
        "thickness_m": thickness,
        "shear_modulus_kN_m2": g,
        "compression_modulus_kN_m2": e_eff,
        "evidence": evidence,
    }


def shear_strain(horizontal_force_kN, area_m2, shear_modulus_kN_m2, thickness_m):
    """The shear strain of the rubber, EN 1337-3 5.2.3.

    The strain is the shear stress over the shear modulus, γ = τ/G, and the
    code limits it directly: γ ≤ 0,7. The strain at failure, conventionally
    seven times the strain at 0,7 G, is reported next to it because it is the
    quantity the bearing itself is dimensioned for, but it is not the limit
    that the check is made against.
    """
    area = positive(area_m2, "支座面积")
    thickness = positive(thickness_m, "橡胶厚度")
    shear_modulus = positive(shear_modulus_kN_m2, "剪切模量")
    force = abs(finite(horizontal_force_kN, "水平力"))
    # gamma = tau / G = (H / A) / G
    strain = (force / area) / shear_modulus
    # The failure strain is conventionally taken as 7 times the strain at
    # 0,7 G. It is reported for reference; the design limit is 0,7.
    failure_strain = 7.0 * MAX_SHEAR_STRAIN
    return {"strain": strain, "ratio": strain / MAX_SHEAR_STRAIN,
            "limit_ratio": MAX_SHEAR_STRAIN,
            "failure_strain": failure_strain,
            "utilisation": strain / MAX_SHEAR_STRAIN,
            "tau_kpa": force / area}


def horizontal_stiffness_profile(family, area_m2, rubber_thickness_m,
                                 shear_modulus_kN_m2=900.0,
                                 compression_modulus_kN_m2=500000.0,
                                 free_slip_ratio=0.01, rotational_stiffness=None):
    """Stiffness of the three bearing families in the global axes.

    The result is written directly in the form the finite element model
    expects: six global degrees of freedom per support, where a free
    direction carries no stiffness at all.

    The rotational stiffness of an elastomeric bearing is small but never
    zero. A bearing that is free to rotate about every axis leaves the
    member it supports as a mechanism, and the analysis returns unbounded
    displacements instead of a warning. It is therefore derived from the
    bearing geometry unless the caller supplies a tested value.
    """
    evidence = Evidence()
    evidence.add(Citation("EN 1337-4 / EN 1337-5 / EN 1337-6", "5",
                           "支座转动与水平位移约束", verified=False,
                           note="滑动支座水平位移限值通常取 0,01 倍跨径"))
    name = str(family).strip().upper()
    base = elastomeric_stiffness(area_m2, rubber_thickness_m, shear_modulus_kN_m2,
                                 compression_modulus_kN_m2)
    # Rotational stiffness of a pad in simple bending, K = E I / t, with the
    # second moment of the bearing plan area.
    if rotational_stiffness is None:
        side = math.sqrt(area_m2)
        inertia = side ** 4 / 12.0
        rotational_stiffness = compression_modulus_kN_m2 * inertia / rubber_thickness_m
    if name in ("FIXED", "固定支座", "FIX"):
        # The anchors of a fixed bearing hold both horizontal directions; the
        # vertical force still passes through the bearing itself.
        stiffness = [RIGID_STIFFNESS, RIGID_STIFFNESS, base["k_vertical_kN_m"],
                     0.0, 0.0, 0.0]
        kind = "固定支座：约束两向平动，允许转动"
    elif name in ("GUIDED", "导向支座", "GUIDE"):
        stiffness = [0.0, base["k_horizontal_kN_m"], base["k_vertical_kN_m"],
                     0.0, rotational_stiffness, 0.0]
        kind = "导向支座：约束横向与竖向，允许纵向滑移"
    elif name in ("POT", "球型支座", "POTBEARING"):
        # A pot bearing slides almost freely; only a small friction restraint
        # remains. The vertical stiffness is the one of the pot seal.
        stiffness = [0.0, 0.0, base["k_vertical_kN_m"], 0.0, 0.0, 0.0]
        kind = "球型支座：水平自由，仅约束竖向"
    elif name in ("ELASTOMERIC", "板式支座", "板式橡胶支座"):
        stiffness = [base["k_horizontal_kN_m"], base["k_horizontal_kN_m"],
                     base["k_vertical_kN_m"], rotational_stiffness,
                     rotational_stiffness, rotational_stiffness]
        kind = "板式橡胶支座：约束三向平动，转动由橡胶层提供有限刚度"
    else:
        raise ValueError(f"未知支座类型 {family}")
    return {"family": name, "kind": kind, "stiffness": stiffness,
            "free_slip_ratio": free_slip_ratio,
            "rotational_stiffness_kNm_rad": rotational_stiffness,
            "evidence": evidence}


def rotation_limit(bearing_type):
    """Permitted rotation of the bearing, in radians."""
    name = str(bearing_type).strip().upper()
    if name in ("POT", "球型支座", "POTBEARING"):
        return 0.02
    if name in ("ELASTOMERIC", "板式支座", "板式橡胶支座"):
        return 0.01
    return 0.005


def horizontal_displacement_limit(span_m, family):
    """Permitted longitudinal movement of the bearing, in metres."""
    span = positive(span_m, "跨径")
    if str(family).strip().upper() in ("POT", "球型支座", "POTBEARING"):
        return 0.01 * span
    return 0.0


def bearing_reactions(vertical_kN, horizontal_kN, moment_kNm, k_horizontal_kN_m,
                      k_vertical_kN_m, area_m2):
    """Rotation of an elastomeric bearing under the applied actions.

    The rotation follows from the eccentricity of the vertical reaction, the
    shear deformation follows from the horizontal force.
    """
    area = positive(area_m2, "支座面积")
    vertical = abs(finite(vertical_kN, "竖向反力"))
    horizontal = abs(finite(horizontal_kN, "水平力"))
    moment = abs(finite(moment_kNm, "力矩"))
    eccentricity = moment / vertical if vertical > 1e-9 else 0.0
    rotation = eccentricity / (0.5 * math.sqrt(area / math.pi)) if area > 0 else 0.0
    shear = horizontal / (finite(k_horizontal_kN_m, "水平刚度") * 1.0) if k_horizontal_kN_m else 0.0
    settlement = vertical / finite(k_vertical_kN_m, "竖向刚度") if k_vertical_kN_m else 0.0
    return {"eccentricity_m": eccentricity, "rotation_rad": rotation,
            "shear_deformation_m": shear, "settlement_m": settlement}


def bearing_check(family, area_m2, rubber_thickness_m=0.045,
                  shear_modulus_kN_m2=900.0, compression_modulus_kN_m2=500000.0,
                  vertical_kN=0.0, horizontal_kN=0.0, moment_kNm=0.0,
                  rotation_rad=None, horizontal_movement_m=None, span_m=None,
                  vertical_strain_limit=None, trace=None):
    """The serviceability check of a bearing, EN 1337.

    The check is driven by the actions the model produced: the vertical
    reaction, the horizontal force and the moment at the seat. Four limits
    are applied.

    * the **shear strain** of the rubber, γ = τ/G ≤ 0,7 (EN 1337-3 5.2.3);
    * the **rotation** of the bearing against the permitted value of its
      family (EN 1337-4, EN 1337-8);
    * the **eccentricity** of the reaction, which has to stay inside the
      middle third of the bearing so that the pressure block stays
      compressive;
    * the **horizontal movement**, which a sliding bearing has to be able to
      follow.

    The vertical compression strain is reported as well; the limit is a
    property of the bearing type and of the rubber, so it is only checked when
    the project gives one.
    """
    name = str(family).strip().upper()
    area = positive(area_m2, "支座面积")
    thickness = positive(rubber_thickness_m, "橡胶层厚度")
    evidence = Evidence()
    evidence.add(Citation("EN 1337-3", "5.2.3", "弹性支座的剪切应变限值",
                           verified=False,
                           note="EN 1337 原文不在本地规范目录，限值取自长期工程做法"))
    evidence.add(Citation("EN 1337-4 / EN 1337-8", "5.1", "支座转动与位移限值",
                           verified=False))
    items = []
    vertical = abs(finite(vertical_kN, "竖向反力"))
    horizontal = abs(finite(horizontal_kN, "水平力"))
    moment = abs(finite(moment_kNm, "支座力矩"))
    # 1. The shear strain of the rubber.
    shear = shear_strain(horizontal, area, shear_modulus_kN_m2, thickness)
    items.append({"name": "剪切应变", "value": shear["strain"],
                  "limit": MAX_SHEAR_STRAIN, "ratio": shear["ratio"],
                  "status": "满足" if shear["ratio"] <= 1.0 else "超限",
                  "unit": "—"})
    # 2. The rotation of the bearing.
    limit = rotation_limit(name)
    eccentricity = moment / vertical if vertical > 1e-9 else 0.0
    radius = 0.5 * math.sqrt(area / math.pi)
    computed_rotation = eccentricity / radius if radius > 0 else 0.0
    rotation = computed_rotation if rotation_rad is None else abs(finite(rotation_rad, "转角"))
    rotation_ratio = rotation / limit if limit else None
    items.append({"name": "支座转角", "value": rotation, "limit": limit,
                  "ratio": rotation_ratio,
                  "status": "满足" if rotation_ratio is not None and rotation_ratio <= 1.0
                            else "超限",
                  "unit": "rad"})
    # 3. The eccentricity of the reaction.
    kern = radius / 2.0
    eccentricity_ratio = eccentricity / kern if kern > 0 else None
    items.append({"name": "反力偏心距", "value": eccentricity, "limit": kern,
                  "ratio": eccentricity_ratio,
                  "status": "满足" if eccentricity_ratio is not None and eccentricity_ratio <= 1.0
                            else "超限",
                  "unit": "m"})
    # 4. The horizontal movement of a sliding bearing.
    if horizontal_movement_m is not None and span_m is not None:
        movement = abs(finite(horizontal_movement_m, "水平位移"))
        movement_limit = horizontal_displacement_limit(span_m, name)
        movement_ratio = movement / movement_limit if movement_limit else None
        items.append({"name": "水平位移", "value": movement, "limit": movement_limit,
                      "ratio": movement_ratio,
                      "status": "满足" if movement_ratio is not None and movement_ratio <= 1.0
                                else "超限",
                      "unit": "m"})
    # 5. The vertical compression strain, reported with the limit of the
    #    project when there is one.
    strain = vertical / (positive(compression_modulus_kN_m2, "压缩模量") * area * thickness)
    items.append({"name": "竖向压缩应变", "value": strain,
                  "limit": vertical_strain_limit,
                  "ratio": strain / vertical_strain_limit if vertical_strain_limit else None,
                  "status": "待补资料" if not vertical_strain_limit
                            else ("满足" if strain <= vertical_strain_limit else "超限"),
                  "unit": "—"})
    status = "满足"
    for item in items:
        if item["status"] == "超限":
            status = "超限"
            break
        if item["status"] == "待补资料" and status == "满足":
            status = "待补资料"
    if trace is not None:
        trace.add(get("EN1337.shear.strain"),
                  {"strain": shear["strain"], "horizontal_kN": horizontal,
                   "area_m2": area, "shear_modulus_kN_m2": shear_modulus_kN_m2},
                  result=shear["ratio"])
        trace.add(get("EN1337.rotation"),
                  {"rotation_rad": rotation, "eccentricity_m": eccentricity,
                   "vertical_kN": vertical, "moment_kNm": moment},
                  result=rotation)
    return {"family": name, "status": status, "checks": items,
            "shear_strain": shear, "eccentricity_m": eccentricity,
            "rotation_rad": rotation, "vertical_strain": strain,
            "evidence": evidence}
