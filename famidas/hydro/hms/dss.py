"""DSS pathname rules, expressed without any HEC-DSS dependency.

The backend never links the HEC-DSS library; it only needs to build the
pathnames it asks the HMS Jython runtime for and to match the catalogue that
comes back.  Everything here is therefore plain python and unit-testable.

A HEC-DSS pathname has six parts::

    /A/B/C/D/E/F/

``A`` basin, ``B`` location, ``C`` parameter, ``D`` data block date,
``E`` interval, ``F`` version.  The data block date is chosen by the library
when a record is written, so a match has to be exact on the other five parts
and accept *any* block date.
"""
from __future__ import annotations

import re

from ..contracts import ContractError

#: The six parts of a DSS pathname.
PATHNAME_PARTS = ("A", "B", "C", "D", "E", "F")

_INTERVAL_UNITS = (
    ("SECOND", "Second"),
    ("MIN", "Minute"),
    ("HOUR", "Hour"),
    ("DAY", "Day"),
    ("WEEK", "Week"),
    ("MONTH", "Month"),
    ("YEAR", "Year"),
)

_INTERVAL_RE = re.compile(r"^\s*(\d+)\s*([A-Za-z]*)\s*$")

#: DSS time types the module understands.
FLOW_TYPES = ("INST-VAL", "PER-AVER", "PER-CUM", "INST-CUM")


def normalise_interval(text):
    """Return the canonical DSS spelling of an interval, e.g. ``5MIN`` -> ``5Minute``.

    The DSS library rewrites the ``E`` part when a record is written
    (``10MIN`` is stored as ``10Minute``), so a pathname written by hand and
    the pathname that comes back from the catalogue never compare equal as
    plain strings.
    """
    if text is None:
        return ""
    match = _INTERVAL_RE.match(str(text))
    if not match:
        raise ContractError(f"无法识别的 DSS 时间间隔：{text!r}")
    count = int(match.group(1))
    unit = match.group(2).upper()
    for prefix, canonical in _INTERVAL_UNITS:
        if unit.startswith(prefix) or (not unit and prefix == "MIN"):
            return f"{count}{canonical}"
    raise ContractError(f"无法识别的 DSS 时间间隔单位：{text!r}")


def parse_pathname(pathname):
    """Split a DSS pathname into its six parts (missing parts become ``''``)."""
    if not isinstance(pathname, str):
        raise ContractError(f"DSS pathname 必须是字符串：{pathname!r}")
    text = pathname.strip()
    if not text.startswith("/"):
        raise ContractError(f"DSS pathname 必须以 '/' 开头：{pathname!r}")
    body = text[1:]
    if body.endswith("/"):
        body = body[:-1]
    parts = body.split("/")
    if len(parts) > 6:
        raise ContractError(f"DSS pathname 段数超过 6：{pathname!r}")
    parts += [""] * (6 - len(parts))
    return {name: parts[index].strip() for index, name in enumerate(PATHNAME_PARTS)}


def format_pathname(parts):
    """Build a pathname from a mapping of the six parts."""
    missing = [name for name in PATHNAME_PARTS if name not in parts]
    if missing:
        raise ContractError(f"DSS pathname 缺少段：{missing}")
    body = "/".join(str(parts[name]).strip() for name in PATHNAME_PARTS)
    return "/" + body + "/"


def logical_key(pathname):
    """The identity of a logical data set: everything but the block date."""
    parts = parse_pathname(pathname)
    return tuple(parts[name] for name in ("A", "B", "C", "E", "F"))


def block_date(pathname):
    return parse_pathname(pathname)["D"]


def matches(pathname, *, a, b, c, e, f):
    """True when ``pathname`` has exactly the given parts (block date ignored)."""
    parts = parse_pathname(pathname)
    if parts["E"]:
        if normalise_interval(parts["E"]) != normalise_interval(e):
            return False
    elif e:
        return False
    return (parts["A"] == (a or ""), parts["B"] == (b or ""),
            parts["C"] == (c or ""), parts["F"] == (f or "")) == (True, True, True, True)


def select_records(catalogue, *, a, b, c, e, f, what="记录"):
    """Return every catalogue entry of one logical data set.

    A record may be split over several data block dates; all of them belong
    to the same logical data set and are returned together.  Anything else is
    an error: zero matches means the record is missing, more than one
    distinct logical data set means the request is ambiguous.  Taking the
    first match would silently report the wrong series.
    """
    found = [item for item in catalogue if matches(item, a=a, b=b, c=c, e=e, f=f)]
    if not found:
        raise ContractError(
            f"{what} 未在 DSS 目录中找到：/A={a}/B={b}/C={c}/E={e}/F={f}/")
    keys = {logical_key(item) for item in found}
    if len(keys) > 1:
        raise ContractError(
            f"{what} 匹配到多个逻辑数据集（{len(keys)} 个），必须精确匹配："
            + "、".join("/".join(key) for key in sorted(keys)))
    return sorted(found)


def distinct_values(catalogue, part):
    """All non-empty values of one pathname part, in catalogue order."""
    seen = []
    for item in catalogue:
        value = parse_pathname(item)[part]
        if value and value not in seen:
            seen.append(value)
    return seen


def flow_output_pathname(element, run_name, *, interval, block="", a=""):
    """The pathname HMS writes for the flow of one element.

    Measured on HEC-HMS 4.14 sample projects (``castro/Current.dss``)::

        //OUTLET/FLOW/16Jan1973/5Minute/RUN:CURRENT/

    The element name and the run name are upper-cased by HEC-HMS, the interval
    is written in the canonical ``5Minute`` spelling and the block date is
    the day the record starts on.
    """
    return format_pathname({
        "A": a, "B": str(element).upper(), "C": "FLOW", "D": block,
        "E": normalise_interval(interval), "F": f"RUN:{str(run_name).upper()}",
    })


def precipitation_input_pathname(gage_name, *, interval, block="", a="FAMIDAS",
                                 f_part="OBS"):
    """The pathname FAMIDAS writes for the input rainfall of one scenario.

    It follows the ``PRECIP-INC`` convention of the HEC-HMS 4.14 sample
    project ``castro`` (record type ``PER-CUM``).
    """
    return format_pathname({
        "A": a, "B": str(gage_name).upper(), "C": "PRECIP-INC", "D": block,
        "E": normalise_interval(interval), "F": f_part,
    })
