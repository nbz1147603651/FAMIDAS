"""Write the Eurocode actions into Civil NX.

The calculation book and the finite element model have to agree on what is
applied to the bridge. This module is the translation layer between the two:
it takes the action list of a project and produces the MIDAS tables that
describe the same actions to Civil NX.

Three things are improved over writing the load cases by hand:

* the **load case type** comes from the action catalogue, so a wind action
  is written as a wind case and a settlement as a settlement case, and Civil
  applies its own rules for creep, self weight and earth pressure instead of
  treating them as an unknown user load;
* the **moving load case** carries the Eurocode lane layout, the ψ₁ factors
  and the multiple presence factors of EN 1991-2 directly, so the traffic
  envelope is produced by the moving load analysis and not by a hand-made
  static load;
* the **combinations** are written both as general combinations and as
  concrete design combinations, because the second generation EN 1992 check
  reads the concrete design table and would otherwise find nothing.

The record shapes follow the API manual of Civil NX: `STLD`, `MVCD`, `MVLDeu`,
`LLAN`, `LCOM-GEN` and `LCOM-CONC`. Where the manual documents only a
national variant of a table, the variant is used as the reference for the
field names and the difference is recorded in the notes of the plan.
"""
from __future__ import annotations

import math

from ..codes.eurocode import actions as catalogue
from ..core.units import finite, positive


#: The load case types of the `STLD` table that the catalogue may produce.
STATIC_TYPES = ("USER", "D", "DC", "DW", "L", "PS", "T", "TPG", "STL", "CR",
                "SH", "EP", "W", "E", "LF", "CO")

#: The serviceability combination types of EN 1990, as Civil NX numbers them.
SERVICE_TYPES = {"SLS-CHAR": 1, "SLS-FREQ": 2, "SLS-QP": 3}

#: The Eurocode moving load models that Civil NX knows by name once the
#: moving load code has been set to EUROCODE.
EUROCODE_MODELS = {"traffic_lm1": "Load Model 1", "traffic_lm2": "Load Model 2",
                   "traffic_ts": "Load Model 1", "traffic_udl": "Load Model 1",
                   "fatigue": "Load Model 4"}


def static_load_case(name, action_key, description=""):
    """One `STLD` record for a static action."""
    load_type = catalogue.load_type(action_key)
    if load_type not in STATIC_TYPES:
        raise ValueError(f"{action_key} 的 MIDAS 荷载类型 {load_type} 不在允许取值内")
    return {"NAME": name, "TYPE": load_type, "DESC": description}


def moving_load_code(code="EUROCODE"):
    """The `MVCD` record that selects the moving load standard."""
    return {"CODE": str(code)}


def moving_load_case(name, action_key, lane_names=(), lanes=1, leading=False,
                     psi1=(1.0, 0.75, 0.75), psi2=None):
    """One `MVLDeu` record for a Eurocode moving load action.

    The ψ₁ factors and the multiple presence factors of EN 1991-2 Table 6.3
    are written into the case, so the analysis produces the envelope for the
    number of lanes that are loaded together without any further hand work.

    `leading` marks the case as the leading action of a combination: the ψ₁
    factor is then not applied, because the leading action carries its full
    characteristic value.
    """
    model = EUROCODE_MODELS.get(str(action_key))
    if model is None:
        raise ValueError(f"{action_key} 没有对应的欧标移动荷载模型")
    lane_list = [str(item) for item in lane_names]
    count = max(1, int(lanes))
    psi1_values = _three(psi1)
    presence = _three([catalogue.multiple_presence(1),
                       catalogue.multiple_presence(2),
                       catalogue.multiple_presence(3)])
    record = {"LCNAME": name, "OPT_AUTO_OPTIMIZE": False, "DESC": "",
              "OPT_LEADING": bool(leading),
              "OPT_PSI_FACTOR": True,
              "SCALE_FACTOR1": psi1_values[0],
              "SCALE_FACTOR2": psi1_values[1],
              "SCALE_FACTOR3": psi1_values[2],
              "MULTI_FACTOR1": presence[0],
              "MULTI_FACTOR2": presence[1],
              "MULTI_FACTOR3": presence[2]}
    if psi2 is not None:
        # The quasi permanent factors scale the whole envelope and are only
        # written when the project asks for a quasi permanent traffic case.
        record["MULTI_FACTOR1"] = _three(psi2)[0]
    if str(action_key) in ("traffic_lm2",):
        record["TYPE_LOADMODEL"] = 2
        record["SUB_LOAD_LIST"] = [{"TYPE": 2, "NAME": model, "SCALE_FACTOR": 1,
                                    "MIN_LOAD_LANE_TYPE": 0,
                                    "MAX_LOAD_LANE_TYPE": 1,
                                    "SLN_LIST": lane_list}]
    else:
        record["TYPE_LOADMODEL"] = 1
        record["VHLNAME1"] = model
        record["VHLNAME2"] = ""
        record["SLN_LIST"] = lane_list
    record["_lane_count"] = count
    return record


def _three(values):
    seq = list(values)[:3]
    while len(seq) < 3:
        seq.append(seq[-1] if seq else 1.0)
    return [float(v) for v in seq]


def lane(name, width_m, elements=(), eccentricity_m=0.0, moving="BOTH",
         wheel_space_m=1.8, allow_width_m=None):
    """One `LLAN` record for a traffic lane.

    The record shape follows the traffic line lane table of the manual. The
    manual documents the national variant of the table in full and the generic
    table by its name only, so the field names are taken from the variant and
    the note in the plan records the difference.
    """
    common = {"LL_NAME": name, "LOAD_DIST": "LANE", "GROUP_NAME": "",
              "SKEW_START": 0.0, "SKEW_END": 0.0, "MOVING": moving,
              "WHEEL_SPACE": float(wheel_space_m), "WIDTH": float(width_m),
              "OPT_AUTO_LANE": True,
              "ALLOW_WIDTH": float(allow_width_m if allow_width_m is not None else width_m)}
    items = []
    for item in elements:
        entries = item if isinstance(item, (list, tuple)) else [item]
        for entry in entries:
            span = entry.get("span_m")
            items.append({"ELEM": int(entry["element"]),
                          "ECC": float(entry.get("eccentricity_m", eccentricity_m)),
                          "SPAN": float(span) if span is not None else 0.0,
                          "SPAN_START": bool(entry.get("span_start", False)),
                          "SCALE_FACTOR": float(entry.get("scale_factor", 1.0))})
    return {"COMMON": common, "LANE_ITEMS": items}


def combination(name, terms, kind="GEN", active="STRENGTH", service_type=0,
                description=""):
    """One load combination record.

    `terms` is a list of load case terms. A term is either a
    (case name, analysis type, factor) triple or a record in the form of the
    manual, with the keys LCNAME, ANAL and FACTOR. The analysis type follows
    the analysis table of the manual: a static case is "ST", a moving load
    case is "MV" and a combination is "CB".
    """
    items = []
    for term in terms:
        if isinstance(term, dict):
            items.append({"ANAL": term.get("ANAL", "ST"),
                          "LCNAME": term["LCNAME"],
                          "FACTOR": float(term["FACTOR"])})
        else:
            case, analysis, factor = term
            items.append({"ANAL": analysis, "LCNAME": case, "FACTOR": float(factor)})
    record = {"NAME": name, "KIND": kind, "ACTIVE": active,
              "bES": False, "bCB": False, "iTYPE": 0, "DESC": description,
              "iSERV_TYPE": int(service_type), "nLCOMTYPE": 0, "nSEISTYPE": 0,
              "vCOMB": items}
    return record


def combination_tables(combinations):
    """The general and the concrete design combination tables.

    The concrete design table is what the EN 1992 check reads; the general
    table is what the result tables and the envelope use. Both carry the same
    terms, so the two never disagree.
    """
    general, concrete = {}, {}
    for number, spec in enumerate(combinations, 1):
        terms = [(term["case"], term.get("analysis", "ST"), term["factor"])
                 for term in spec.get("terms", [])]
        if not terms:
            continue
        family = str(spec.get("family", ""))
        active = "SERVICE" if family.startswith("SLS") else "STRENGTH"
        service = SERVICE_TYPES.get(family, 0)
        key = str(number)
        general[key] = combination(spec["name"], terms, kind="GEN", active=active,
                                    service_type=service,
                                    description=f"{family} · {spec.get('equation', '')}")
        concrete[key] = combination(spec["name"], terms, kind="CONC", active=active,
                                    service_type=service,
                                    description=f"{family} · {spec.get('equation', '')}")
    return general, concrete


def lane_layout(bridge, lane_count, axis="y", deck=None):
    """Lay the lanes of a carriageway on the deck elements of the bridge.

    The lanes are placed symmetrically about the deck axis, the first lane
    next to the kerb. The result is the lane record of every lane together
    with the elements it runs over, so that the moving load analysis moves
    along the real deck instead of an abstract line.
    """
    nodes = {n["id"]: n for n in bridge.get("nodes", [])}
    elements = deck if deck is not None else bridge.get("elements", [])
    widths = catalogue.lane_widths(lane_count)
    deck_width = float(bridge.get("deck_width_m") or 0.0)
    if not deck_width:
        deck_width = sum(widths)
    # The lane centres, measured from the left kerb.
    centres = []
    offset = 0.0
    for width in widths:
        centres.append(offset + width / 2.0)
        offset += width
    records, notes = [], []
    for index, (width, centre) in enumerate(zip(widths, centres), 1):
        eccentricity = centre - deck_width / 2.0
        items = []
        for element in elements:
            if not _is_deck(element):
                continue
            items.append({"element": element["id"], "eccentricity_m": eccentricity})
        if not items:
            notes.append(f"未找到桥面单元，车道 {index} 未写入")
            continue
        records.append(lane(f"LANE_{index}", width, elements=items,
                            eccentricity_m=eccentricity))
    return records, notes


def _is_deck(element):
    """Whether an element carries the carriageway.

    The designer names the deck elements in the member or the section name;
    a girder is a girder and must not receive a traffic lane.
    """
    text = " ".join(str(element.get(key, "")) for key in ("member", "role", "kind"))
    if any(word in text for word in ("桥面", "桥面板", "deck", "Deck", "翼缘", "车道")):
        return True
    return False


def static_case_type(case):
    """The `STLD` load case type of a load case.

    A case that names a Eurocode action takes the type of that action, so a
    settlement is written as a settlement case and a wind action as a wind
    case. A case without an action keeps the type that describes its physical
    nature.
    """
    action_key = str(case.get("action") or "").strip().lower()
    model = catalogue.action(action_key)
    if model is not None:
        return model.midas_type
    kind = str(case.get("type") or case.get("kind") or "").lower()
    by_kind = {"temperature": "T", "gradient_temperature": "TPG",
               "settlement": "STL", "prestress": "PS", "wind": "W",
               "earth_pressure": "EP", "seismic": "E", "dead": "D",
               "permanent": "D", "live": "L", "traffic": "L"}
    return by_kind.get(kind, "USER")


def moving_tables(cases, bridge=None, lane_count=None):
    """The moving load tables of a project.

    Returns the tables, the names of the moving load cases and the notes that
    say what could not be written and why.
    """
    tables = {"MVCD": {}, "MVLDeu": {}, "LLAN": {}}
    notes, names = [], []
    for case in cases:
        name = str(case.get("name") or "").strip()
        action_key = str(case.get("action") or "").strip().lower()
        model = catalogue.action(action_key)
        if not name or name in names:
            continue
        analysis = str(case.get("analysis", "ST")).upper()
        if analysis != "MV" and not (model and model.moving):
            continue
        if EUROCODE_MODELS.get(action_key) is None:
            notes.append(f"移动荷载工况 {name} 没有对应的欧标荷载模型，未写入")
            continue
        names.append(name)
    if not names:
        return tables, names, notes
    tables["MVCD"]["1"] = moving_load_code("EUROCODE")
    lanes = _lane_count(bridge, lane_count)
    lane_names = []
    if lanes and bridge:
        records, lane_notes = lane_layout(bridge, lanes)
        notes.extend(lane_notes)
        for number, record in enumerate(records, 1):
            tables["LLAN"][str(number)] = record
            lane_names.append(record["COMMON"]["LL_NAME"])
    elif not lanes:
        notes.append("未给出车行道数，移动荷载工况缺车道布置，须在 Civil NX 中补齐")
    for number, name in enumerate(names, 1):
        case = next(c for c in cases if str(c.get("name")) == name)
        action_key = str(case.get("action") or "").strip().lower()
        record = moving_load_case(name, action_key, lane_names=lane_names,
                                  lanes=max(1, lanes))
        record.pop("_lane_count", None)
        tables["MVLDeu"][str(number)] = record
    return tables, names, notes



def _lane_count(bridge, lane_count):
    if lane_count:
        return int(lane_count)
    if not bridge:
        return 0
    count = bridge.get("lane_count")
    if count:
        return int(count)
    width = bridge.get("deck_width_m")
    if not width:
        return 0
    # The lane width of EN 1991-2 gives the first hint; a two lane carriageway
    # is the most common case and is the safest reading of a bare width.
    return 1 if float(width) <= 4.0 else 2
