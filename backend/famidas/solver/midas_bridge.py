"""MIDAS Civil NX API modelling for the whole bridge.

The layer turns a bridge model into an ordered list of API requests. Two
things distinguish it from a plain table writer:

* the whole bridge is assembled, so the superstructure and the substructure
  share one coordinate system and one node numbering, and the bearings
  appear as real boundary elements between them;
* the results the API can produce on its own are requested too, so the
  P-M interaction diagram comes back from Civil NX and can be compared with
  the independent fibre kernel of the workbench.

Every request carries a label so the calculation book can show what was
sent, and the plan is inspectable before anything is run.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict

from ..core.formula import Trace, get
from ..core.provenance import Citation, Evidence
from ..core.units import finite, positive


#: The database tables the bridge model is written to, in publication order.
TABLE_ORDER = (
    "UNIT", "MATL", "SECT", "SECF", "NODE", "ELEM",
    "RIGD", "ELNK", "CONS", "NSPR",
    "STLD", "BODF", "BMLD", "CNLD", "ETMP", "MVCD", "LLAN", "MVHL", "MVLDeu",
    "TDNT", "TDNA", "TDPL", "LCOM-GEN",
)


def request(label, method, path, body=None, **extra):
    """One API call in the plan."""
    return dict(label=label, method=method, path=path, body=body, **extra)


def _material(entry):
    """Build a MATL record from the domain material.

    The designer export names a material by its Chinese grade and leaves the
    mechanical properties to the standard, so the grade is resolved first.
    """
    if "midas" in entry:
        return entry["midas"]
    from ..ingest.materials import resolve as resolve_material
    entry = resolve_material(entry)
    # Civil accepts CONC, STEEL, SRC and USER only; a prestressing strand is
    # published as steel, which is what it is mechanically.
    kinds = {"concrete": "CONC", "steel": "STEEL", "prestressing": "STEEL",
             "user": "USER"}
    material_type = kinds.get(str(entry.get("type", "user")).lower())
    if not material_type:
        raise ValueError(f"未知材料类型 {entry.get('type')}")
    param = {"P_TYPE": 2,
             "ELAST": finite(entry["e_kN_m2"], "弹性模量"),
             "DEN": finite(entry["weight_kN_m3"], "容重"),
             "POISN": finite(entry["poisson"], "泊松比"),
             "MASS": 0}
    if "alpha_per_C" in entry:
        param["THERMAL"] = finite(entry["alpha_per_C"], "线膨胀系数")
    # Civil expects the full record shape even when the thermal fields are
    # unused; a partial record is rejected with "Wrong Field".
    record = {"TYPE": material_type, "NAME": entry["name"],
              "HE_SPEC": 0, "HE_COND": 0, "PLMT": 0, "P_NAME": "",
              "bMASS_DENS": False, "DAMP_RAT": 0.05,
              "PARAM": [param]}
    if material_type == "CONC":
        for key, field in (("fck_mpa", "FCK"), ("fc_mpa", "FC"),
                           ("ft_mpa", "FT"), ("fyk_mpa", "FYK"),
                           ("ec_mpa", "EC")):
            if key in entry:
                param[field] = finite(entry[key], key)
    return record


def _section(entry):
    """Build a SECT record.

    A section from the designer is an arbitrary outline — a box girder, a
    hollow slab, a wall. Publishing it as a solid rectangle would make Civil
    compute the stiffness of a plate that has nothing to do with the real
    section, so a polygon is published with its own outline and Civil
    integrates it. A plain rectangle keeps the simple shape record.

    The stiffness of a general outline cannot be supplied directly: the
    `SECF` table holds scale factors, not values, and the `STIFF` block of a
    value section reads back as zero. The outline is therefore the only
    faithful way to describe the section.
    """
    if "midas" in entry:
        return entry["midas"]
    from ..midas_geometry import _polygon
    from ..geometry import polygon_properties
    height = finite(entry.get("height_m"), "截面高")
    width = finite(entry.get("width_m"), "截面宽")
    if min(width, height) <= 0:
        raise ValueError(f"截面 {entry.get('name')} 尺寸必须为正")
    rings = entry.get("rings")
    if rings and len(rings) > 0:
        geometry = {**polygon_properties(rings), "rings": rings}
        return {"SECTTYPE": "VALUE", "SECT_NAME": entry["name"], "CALC_OPT": True,
                "SECT_BEFORE": {"OFFSET_PT": "CC", "OFFSET_CENTER": 0, "USER_OFFSET_REF": 0,
                                "HORZ_OFFSET_OPT": 0, "USERDEF_OFFSET_YI": 0,
                                "VERT_OFFSET_OPT": 0, "USERDEF_OFFSET_ZI": 0,
                                "USE_SHEAR_DEFORM": True, "USE_WARPING_EFFECT": False,
                                "SHAPE": "GEN", "SECT_I": _polygon(geometry)}}
    return {"SECTTYPE": "DBUSER", "SECT_NAME": entry["name"],
            "SECT_BEFORE": {"OFFSET_PT": "CC", "OFFSET_CENTER": 0, "USER_OFFSET_REF": 0,
                            "HORZ_OFFSET_OPT": 0, "VERT_OFFSET_OPT": 0, "DATATYPE": 2,
                            "SHAPE": "SB", "USE_SHEAR_DEFORM": True,
                            "USE_WARPING_EFFECT": False,
                            "SECT_I": {"vSIZE": [height, width] + [0] * 8}}}


def _section_stiffness(entry):
    """Section stiffness published through the SECF table.

    Civil NX computes area and moments of inertia from the geometry, but the
    effective shear areas and the torsional resistance have to be supplied.
    When they are missing the member behaves as if it had no shear or
    torsional stiffness, which silently invalidates the shear and torsion
    results. They are therefore computed from the geometry when possible and
    flagged when they are not.
    """
    height = finite(entry.get("height_m"), "截面高")
    width = finite(entry.get("width_m"), "截面宽")
    if min(width, height) <= 0:
        return None, "截面尺寸无效，未计算剪切与扭转刚度"
    short, long = sorted((width, height))
    # Shear area of a solid rectangle.
    a_shear = 5.0 / 6.0 * width * height
    # Saint-Venant torsion constant of a solid rectangle.
    series = sum(math.tanh(n * math.pi * long / (2.0 * short)) / n ** 5
                 for n in range(1, 60, 2))
    j = long * short ** 3 / 3.0 * (1.0 - 192.0 * short * series / (math.pi ** 5 * long))
    record = {"AREA_SF": width * height,
              "ASY_SF": a_shear, "ASZ_SF": a_shear,
              "IYY_SF": width * height ** 3 / 12.0,
              "IZZ_SF": height * width ** 3 / 12.0,
              "IXX_SF": j}
    for source, target in (("area_m2", "AREA_SF"), ("iy_m4", "IYY_SF"),
                           ("iz_m4", "IZZ_SF"), ("j_m4", "IXX_SF")):
        if source in entry:
            record[target] = finite(entry[source], source)
    return record, None


def section_stiffness_table(sections, blockers):
    """Build the SECF assignment keyed by section number."""
    table = {}
    for section in sections:
        record, warning = _section_stiffness(section)
        if warning:
            blockers.append(f"{section.get('name', '截面')} {warning}")
            continue
        table[str(section["id"])] = {"ITEMS": [{"ID": 1, **record}]}
    return table


def bearing_element(support):
    """Turn a support with a bearing stiffness into CONS and NSPR records.

    The constraint pattern is seven characters: the six degrees of freedom
    followed by RW, which only Civil uses. A degree of freedom is either
    restrained through CONS or carried by a spring through NSPR, never both.

    A support whose source carries no restraint pattern is not restrained at
    all: the bearing stiffness alone carries it. Publishing an empty or
    duplicated constraint for such a support corrupts the stiffness matrix.
    """
    node = support.get("node")
    if node is None:
        raise ValueError("支座缺少节点")
    pattern = support.get("restraint")
    if pattern is None:
        pattern = "000000"
    pattern = str(pattern).strip()
    if not pattern or set(pattern) - {"0", "1"}:
        pattern = "000000"
    if len(pattern) != 6:
        raise ValueError("支座约束须为六位 0/1")
    records = []
    if "1" in pattern:
        # Civil expects DX DY DZ RX RY RZ RW; the warping flag stays free.
        records.append(("CONS", node, {"CONSTRAINT": pattern + "0"}))
    stiffness = support.get("spring") or [0.0] * 6
    if len(stiffness) != 6:
        raise ValueError("支座刚度应为六个分量")
    if any(stiffness):
        if any(value and flag == "1" for value, flag in zip(stiffness, pattern)):
            raise ValueError(f"支座节点 {node} 的刚性约束与弹簧作用在同一自由度")
        records.append(("NSPR", node, {"TYPE": "LINEAR", "F_S": [False] * 6,
                                       "SDR": list(stiffness), "DAMPING": False,
                                       "Cr": [0, 0, 0, 0, 0, 0], "FormType": 0,
                                       "EFFAREA": 0, "DK": [0, 0, 0]}))
    return records


def build_bridge_plan(model, design, blockers=None, member=None):
    """Compile the whole bridge into an ordered list of API requests.

    `model` holds the assembled nodes, elements, sections, materials,
    supports and connections of both the superstructure and the
    substructure. `design` holds the load cases and the combinations.
    """
    blockers = list(blockers or [])
    # An assumption is a documented substitution the model can be built with;
    # a blocker is something that makes the model wrong. They are kept apart
    # so that a run is refused only for a real defect.
    assumptions = []
    requests = [request("核对空白文档", "GET", "/ope/projectstatus"),
                request("新建 MIDAS 项目", "POST", "/doc/new", {}),
                request("保存独立模型", "POST", "/doc/saveas",
                        {"Argument": "{run_dir}/model.mcb"})]
    db = defaultdict(dict)
    try:
        for material in model.get("materials", []):
            db["MATL"][str(material["id"])] = _material(material)
        for section in model.get("sections", []):
            db["SECT"][str(section["id"])] = _section(section)
        if not db["MATL"] or not db["SECT"]:
            blockers.append("模型缺少可发布的材料或截面")
        for node in model.get("nodes", []):
            db["NODE"][str(node["id"])] = {axis.upper(): finite(node[axis], "节点坐标")
                                           for axis in ("x", "y", "z")}
        section_material = {str(s["id"]): s.get("material_id") for s in model.get("sections", [])}
        # A masonry wall carries no material of its own in the source. The
        # concrete of the same member is used instead, and the substitution
        # is recorded because it is an assumption and not a source fact.
        fallback_material = None
        for material in model.get("materials", []):
            if str(material.get("type", "")).lower() in ("混凝土", "concrete"):
                fallback_material = material["id"]
                break
        substituted = set()
        for element in model.get("elements", []):
            section = str(element["section"])
            material = element.get("material") or section_material.get(section)
            if material is None:
                material = fallback_material
                substituted.add(element.get("member"))
            if section not in db["SECT"] or str(material) not in db["MATL"]:
                blockers.append(f"单元 {element.get('id')}（{element.get('member')}）"
                                f"引用未发布的材料或截面")
                continue
            db["ELEM"][str(element["id"])] = {
                "TYPE": "BEAM", "NODE": [element["i"], element["j"]] + [0] * 6,
                "MATL": material, "SECT": element["section"],
                "ANGLE": finite(element.get("angle_deg", 0), "单元转角")}
        # A substituted material is an assumption, not a blocker: the model can
        # be built and solved, and the assumption travels with the result.
        for member in sorted(filter(None, substituted)):
            assumptions.append(f"构件 {member} 在源模型中未指定材料，"
                               f"已暂用同构件的混凝土材料，须按设计图核对")
        if not db["NODE"] or not db["ELEM"]:
            blockers.append("缺少有限元节点或单元")
        # A support appears once per construction stage. The records are
        # deduplicated by node and pattern so that a seat is published once.
        published = set()
        for support in model.get("supports", []):
            for table, node, record in bearing_element(support):
                key = (table, str(node), json.dumps(record, sort_keys=True))
                if key in published:
                    continue
                published.add(key)
                bucket = db[table].setdefault(str(node), {"ITEMS": []})
                bucket["ITEMS"].append({"ID": len(bucket["ITEMS"]) + 1, **record})
        # The bearing links created by the bridge assembly connect a girder
        # seat to the substructure. They are published as elastic links so
        # that the bearing stiffness carries the load between the two parts.
        for link in model.get("bearing_links", []) or []:
            i, j = link.get("i"), link.get("j")
            if str(i) not in db["NODE"] or str(j) not in db["NODE"] or i == j:
                blockers.append(f"支座连接 {link.get('name')} 端节点无效")
                continue
            stiffness = link.get("stiffness") or [0.0] * 6
            if len(stiffness) != 6 or min(stiffness) < 0:
                blockers.append(f"支座连接 {link.get('name')} 刚度分量无效")
                continue
            # Civil keys a link by a number. A non numeric key is accepted by
            # the request but discarded by the database, and the read back
            # stays empty, which silently leaves the girder unsupported.
            key = str(len(db["ELNK"]) + 1)
            db["ELNK"][key] = {
                "NODE": [i, j], "LINK": "GEN", "ANGLE": 0,
                "R_S": [False] * 6, "SDR": list(stiffness),
                "bSHEAR": False, "DR": [0.0, 0.0]}
        for link in model.get("connections", []):
            kind = link.get("type")
            if link.get("i") is None or link.get("j") is None:
                # A rigid arm names its node group as a string and carries no
                # resolved node. It is a local stiffening detail, so the model
                # can be built without it and the gap is recorded.
                assumptions.append(
                    f"连接 {link.get('definition', {}).get('name', link.get('id'))} "
                    f"（{kind}）未解析出端节点，未纳入模型，须按源模型的节点组人工确认")
                continue
            i, j = link["i"], link["j"]
            if str(i) not in db["NODE"] or str(j) not in db["NODE"] or i == j:
                blockers.append(f"连接 {link.get('id')} 端节点无效")
                continue
            if kind in ("rigid", "rigid_arm_v4", "m_data_master_slave_constraint"):
                # The designer's constraint releases some degrees of freedom
                # because in its own single beam model the virtual deck is the
                # girder seat. Here the bearing is an explicit elastic link,
                # so the virtual deck has to be tied to the cap in every
                # degree of freedom; a partial tie would leave the remaining
                # ones free and the whole bridge as a mechanism.
                bucket = db["RIGD"].setdefault(str(i), {"ITEMS": []})
                # The same constraint appears once per construction stage.
                # Publishing a slave twice makes Civil reject the model, so a
                # slave is only ever listed once for a master.
                slaves = [s for s in dict.fromkeys(
                    [item["S_NODE"][0] for item in bucket["ITEMS"]] + [j])]
                bucket["ITEMS"] = [{"ID": number + 1, "DOF": 111111, "S_NODE": [s]}
                                   for number, s in enumerate(slaves)]
                released = link.get("dof")
                if kind == "m_data_master_slave_constraint" and released and released != "111111":
                    assumptions.append(
                        f"连接 {link.get('name', link.get('id'))} 在源模型中释放了 "
                        f"{released}，本模型改用弹性连接表达支座，已改为全自由度绑定")
            elif link.get("type") == "elastic":
                stiffness = link.get("stiffness") or []
                if len(stiffness) != 6 or min(stiffness) < 0:
                    blockers.append(f"连接 {link.get('id')} 刚度分量无效")
                db["ELNK"][str(link["id"])] = {
                    "NODE": [i, j], "LINK": "GEN", "ANGLE": 0,
                    "R_S": [False] * 6, "SDR": list(stiffness),
                    "bSHEAR": False, "DR": [0.0, 0.0]}
            else:
                blockers.append(f"未知连接形式 {link.get('type')}")
        for tendon in model.get("tendons", []):
            raw = tendon.get("midas", {})
            if not all(raw.get(key) for key in ("property", "profile", "prestress")):
                blockers.append(f"钢束 {tendon.get('name')} 缺少已核对的特性、形状或张拉记录")
                continue
            for key, table in (("property", "TDNT"), ("profile", "TDNA"), ("prestress", "TDPL")):
                db[table][str(tendon["id"])] = raw[key]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        blockers.append(f"桥梁模型数据不完整：{exc}")
    db["UNIT"]["1"] = {"FORCE": "KN", "DIST": "M", "HEAT": "KJ", "TEMPER": "C"}
    plan = {"requests": requests, "blockers": blockers,
            "assumptions": list(dict.fromkeys(assumptions)),
            "units": {"force": "kN", "length": "m", "temperature": "°C"},
            "tables": {name: len(value) for name, value in db.items() if value}}
    # The tables are published as part of the plan, so a plan that is handed
    # to the runner already carries every record it needs.
    publish_tables(plan, db)
    return plan


def publish_tables(plan, db):
    """Append the publication requests for every filled table."""
    for table in TABLE_ORDER:
        if not db.get(table):
            continue
        method = "PUT" if table in ("UNIT", "MVCD") else "POST"
        plan["requests"].append(request(table, method, "/db/" + table.lower(),
                                        {"Assign": db[table]}))
    return plan


def pm_request(element_ids, design_code="EUROCODE", combination=None):
    """Request the P-M interaction diagram from Civil NX.

    Civil NX computes the diagram itself for a Eurocode or an AASHTO design
    code, using the section, the reinforcement and the load combination.
    Reading it back gives an independent check of the fibre kernel of the
    workbench.
    """
    body = {"Argument": {
        "ELEMS": list(element_ids),
        "DESIGN_CODE": design_code,
    }}
    if combination:
        body["Argument"]["LOAD_COMB"] = combination
    return request("P-M 交互图", "POST", "/pm", body, table="pm")


def parse_pm(response):
    """Read the P-M diagram returned by Civil NX.

    The result is a list of points pairing the axial force with the bending
    moment for each requested element.
    """
    block = response.get("PM")
    if not isinstance(block, dict):
        return {}
    parsed = {}
    for key, value in block.items():
        points = value.get("vPHI_PN_MN") if isinstance(value, dict) else None
        if not isinstance(points, list):
            continue
        rows = []
        for point in points:
            try:
                rows.append({"element": point["ELEM"],
                             "n_kN": float(point["PHI_PN"]),
                             "m_kNm": float(point["PHI_MN"])})
            except (KeyError, TypeError, ValueError):
                continue
        parsed[str(key)] = rows
    return parsed
