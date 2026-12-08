"""Unit handling and numeric validation shared by every layer.

The workbench works in kN and metres throughout. Any value entering the
verification kernel must carry a unit that this module can confirm, so that a
millimetre diameter never silently becomes a metre depth.
"""
from __future__ import annotations

import math


class UnitError(ValueError):
    """A quantity was supplied with a unit the kernel cannot accept."""


def finite(value, label, minimum=None, maximum=None, exclusive=False):
    """Return `value` as a float after checking it is finite and in range."""
    if isinstance(value, bool):
        raise UnitError(f"{label} 必须为数值")
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise UnitError(f"{label} 必须为数值") from None
    if not math.isfinite(out):
        raise UnitError(f"{label} 不是有限数")
    if minimum is not None:
        if exclusive and out <= minimum:
            raise UnitError(f"{label} 须大于 {minimum:g}")
        if not exclusive and out < minimum:
            raise UnitError(f"{label} 不得小于 {minimum:g}")
    if maximum is not None:
        if exclusive and out >= maximum:
            raise UnitError(f"{label} 须小于 {maximum:g}")
        if not exclusive and out > maximum:
            raise UnitError(f"{label} 不得大于 {maximum:g}")
    return out


def positive(value, label):
    return finite(value, label, 0.0, exclusive=True)


def millimetres_to_m(value, label):
    return finite(value, label) / 1000.0


#: Length units accepted by the parameter readers, expressed in metres.
LENGTH = {"m": 1.0, "cm": 0.01, "mm": 0.001}

#: Force units expressed in kN.
FORCE = {"kn": 1.0, "kN": 1.0, "n": 0.001, "N": 0.001, "mn": 1000.0, "MN": 1000.0}


def to_length(value, unit, label):
    factor = LENGTH.get(str(unit).strip().lower())
    if factor is None:
        raise UnitError(f"{label} 的长度单位 {unit!r} 不受支持")
    return finite(value, label) * factor


def to_force(value, unit, label):
    factor = FORCE.get(str(unit).strip())
    if factor is None:
        raise UnitError(f"{label} 的力单位 {unit!r} 不受支持")
    return finite(value, label) * factor


def stress(value, unit, label):
    """Convert a stress to megapascals."""
    key = str(unit).strip().lower()
    if key in ("mpa", "n/mm2"):
        return finite(value, label)
    if key == "kpa":
        return finite(value, label) / 1000.0
    if key == "gpa":
        return finite(value, label) * 1000.0
    raise UnitError(f"{label} 的应力单位 {unit!r} 不受支持")
