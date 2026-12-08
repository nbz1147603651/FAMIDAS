"""Report side of the hydrology module (S11–S15).

The stage modules share the helpers that live here so that they never have to
know about each other:

* :func:`resolve_upstream` finds an upstream product by name, because the
  design doc spreads the GIS products over S03 (outlets), S04 (basins) and
  S05 (terrain characteristics);
* :func:`load_policy` reads the tolerance policy that every numeric check
  refers to;
* :func:`fmt` is the single display-format rule: the internal numbers keep
  their full precision, only the rendering rounds them.

Nothing in this package writes outside its own stage directory.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

from ..contracts import ContractError

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
POLICY_PATH = Path(__file__).resolve().parent / "qa_policy.json"

#: Where an upstream product may live. The design doc puts outlets in S03,
#: basins in S04 and the terrain characteristics in S05, so several slots are
#: accepted for the same file name.
UPSTREAM_SLOTS = {
    "gis_parameters.csv": ("S05_characteristics", "S04_basins"),
    "basins.geojson": ("S04_basins", "S05_characteristics"),
    "longest_path.geojson": ("S05_characteristics", "S04_basins"),
    "outlets.csv": ("S03_outlets", "S05_characteristics"),
    "parameters.csv": ("S06_parameters",),
    "parameter_sources.json": ("S06_parameters",),
    # S09/S10 republish the same table with the final evidence status, so the
    # report reads the newest one instead of the "not run yet" copy from S07.
    "scenarios.csv": ("S10_dss_extract", "S09_hms_run", "S07_rainfall"),
    "rain_summary.json": ("S07_rainfall",),
    "series.csv": ("S10_dss_extract",),
    "dss_catalog.csv": ("S10_dss_extract",),
    "series_metadata.json": ("S10_dss_extract",),
}

#: The QA layers, from the cheapest structural check to the engineering one.
QA_LAYERS = ("structure", "input_consistency", "numeric_consistency",
             "reproducibility", "engineering_reasoning")


def resolve_upstream(ctx, name, *, required=True, slots=None):
    """Return the path of an upstream product, or ``None`` when it is optional.

    A missing product is a ``needs_data`` situation: the stage fails with the
    name of the missing file instead of reusing an older product.
    """
    candidates = tuple(slots) if slots else UPSTREAM_SLOTS.get(name, ())
    for stage in candidates:
        path = ctx.upstream(stage, name)
        if path.is_file():
            return path
    if not required:
        return None
    where = "、".join(candidates) if candidates else "（未登记）"
    raise ContractError(f"缺少上游文件（needs_data）：{name}（期望位置：{where}）")


def require_upstream(ctx, names):
    """Resolve several upstream products, reporting all missing ones at once."""
    found, missing = {}, []
    for name in names:
        path = resolve_upstream(ctx, name, required=False)
        if path is None:
            missing.append(name)
        else:
            found[name] = path
    if missing:
        raise ContractError("缺少上游文件（needs_data）：" + "、".join(missing))
    return found


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_path(path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_policy(path=None) -> dict:
    """Read the tolerance policy and record its digest.

    The policy is the only place where a tolerance is written down, and every
    tolerance carries the reason it was chosen. A check that cannot be decided
    by a number is reported as ``needs_review`` instead.
    """
    target = Path(path or POLICY_PATH)
    if not target.is_file():
        raise ContractError(f"缺少容差策略文件：{target}")
    raw = target.read_bytes()
    try:
        import json
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise ContractError(f"容差策略无法解析：{target}（{exc}）") from exc
    data["sha256"] = sha256_bytes(raw)
    data.setdefault("tolerances", {})
    data.setdefault("layers", list(QA_LAYERS))
    return data


def tolerance(policy, key, default=None):
    """One tolerance from the policy, with its value and its reason."""
    item = (policy.get("tolerances") or {}).get(key)
    if item is None:
        if default is None:
            raise ContractError(f"容差策略缺少条目：{key}")
        return {"value": default, "unit": "", "basis": "未在策略中登记，使用缺省值"}
    return item


def fmt(value, digits=2, none="—"):
    """Format a number for display.

    The number of digits is a *formatting* convention of the report, not a
    statement about the accuracy of the underlying measurement. Internal
    values keep their full precision; only this function rounds them.
    """
    if value is None or value == "":
        return none
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, int):
        return str(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return none
    if digits <= 0:
        return str(int(round(number)))
    # A value that rounds to zero must not be shown as "-0.00".
    if round(number, digits) == 0:
        number = 0.0
    return f"{number:.{digits}f}"


def fmt_full(value, none=""):
    """Export a number without losing precision (used for CSV/JSON products)."""
    if value is None or value == "":
        return none
    if isinstance(value, bool) or isinstance(value, int):
        return str(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return none
    return repr(number)


def macro_name(text, prefix=""):
    """A LaTeX macro name: letters only, no digits and no underscores."""
    words = {"0": "Zero", "1": "One", "2": "Two", "3": "Three", "4": "Four",
             "5": "Five", "6": "Six", "7": "Seven", "8": "Eight", "9": "Nine"}
    out = []
    for char in str(text):
        if char.isascii() and char.isalpha():
            out.append(char)
        elif char.isdigit():
            out.append(words[char])
    name = "".join(out)
    if not name:
        name = "X"
    if not name[0].isalpha():
        name = "Value" + name
    return prefix + name


def relative_percent(value, reference):
    """Relative deviation in percent, ``None`` when the reference is zero."""
    if value is None or reference in (None, 0):
        return None
    try:
        return 100.0 * (float(value) - float(reference)) / float(reference)
    except (TypeError, ValueError):
        return None
