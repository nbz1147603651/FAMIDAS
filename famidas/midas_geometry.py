"""Civil geometry-only transfer for one selected V4 member, including station-varying boxes."""

import json
import math
import re

from .bridge_doctor import _section_geometry
from .geometry import polygon_properties


def member_selection(project, model, member):
    choices = {(e.get("submodel", ""), e.get("member", "")) for e in model["elements"]}
    if isinstance(member, dict):
        key = (member.get("submodel", ""), member.get("member", ""))
    else:
        matches = [x for x in choices if x[1] == member]
        if len(matches) != 1:
            raise ValueError("请选择唯一的子模型和构件")
        key = matches[0]
    if key not in choices:
        raise ValueError("所选子模型和构件不存在")
    elements = [e for e in model["elements"] if (e.get("submodel", ""), e.get("member", "")) == key]
    ids = {e[k] for e in elements for k in ("i", "j")}
    nodes = [n for n in model["nodes"] if n["id"] in ids]
    mat_ids = {e["material"] for e in elements}
    materials = [dict(m) for m in model["materials"] if m["id"] in mat_ids]
    source_code = next((s.get("source_code") for s in project.get("submodels", []) if s["name"] == key[0]), "")
    for m in materials:
        if m.get("type") == "混凝土" and source_code == "2018公路规范" and re.fullmatch(r"C(?:25|30|35|40|45|50|55|60|65|70|75|80)", str(m.get("grade"))):
            m["midas"] = {"TYPE": "CONC", "NAME": m["name"], "PARAM": [
                {"P_TYPE": 1, "STANDARD": "JTG3362-18(RC)", "DB": m["grade"]}]}
    return key, elements, nodes, materials


def _section_at(s, x):
    return _section_geometry(s["source_definition"], x, s["station_labels"])


def _mid_geometry(e, templates):
    x = (e["start_m"] + e["end_m"]) / 2
    start = templates[e["source_section_start"]]
    end = templates[e["source_section_end"]]
    if start["id"] == end["id"]:
        return start, _section_at(start, x)
    if e.get("section_fit_type") != "直线":
        raise ValueError(f"单元 {e['id']} 两端模板不同，缺少已确认的线性插值定义")
    if not (start["type"] == end["type"] == "rectangle" and start["material_id"] == end["material_id"]):
        raise ValueError(f"单元 {e['id']} 两端模板不同，尚未确认其截面插值方式")
    # The V4 raw stations identify the two controlling section definitions.
    # Restrict cross-template geometry interpolation to matched rectangles.
    a, b = e["transition_start_m"], e["transition_end_m"]
    g1, g2 = _section_at(start, a), _section_at(end, b)
    if b <= a or len(g1["rings"]) != 1 or len(g2["rings"]) != 1:
        raise ValueError("矩形截面过渡的控制里程或边界无效")
    f = (x-a) / (b-a)
    if not 0 <= f <= 1:
        raise ValueError("矩形截面过渡里程越界")
    def bounds(g):
        pts = g["rings"][0]["points"]
        return [min(v[0] for v in pts), max(v[0] for v in pts), min(v[1] for v in pts), max(v[1] for v in pts)]
    y0, y1, z0, z1 = [u+(v-u)*f for u, v in zip(bounds(g1), bounds(g2))]
    rings = [{"hole": False, "points": [[y0,z0],[y1,z0],[y1,z1],[y0,z1]]}]
    return start, {**polygon_properties(rings), "rings": rings, "width_m": y1-y0, "height_m": z1-z0}


def _offset(template, g):
    base = template["source_definition"]["baseData"]
    outer = [p for r in g["rings"] if not r["hole"] for p in r["points"]]
    min_y, max_y = min(p[0] for p in outer), max(p[0] for p in outer)
    if base["beamLineY"] not in ("顶缘", "底缘"):
        raise ValueError("未识别截面竖向建模基线")
    vertical = "T" if base["beamLineY"] == "顶缘" else "B"
    if base["beamLineX"] == "中点":
        return {"OFFSET_PT": "C" + vertical, "OFFSET_CENTER": 1, "VERT_OFFSET_OPT": 0}
    try:
        y = float(base["beamLineX"])/1000
    except (ValueError, TypeError):
        raise ValueError("未识别截面横向建模基线") from None
    if not math.isfinite(y) or not min_y <= y <= max_y:
        raise ValueError("源截面横向建模基线超出轮廓")
    delta = y - g["cy_m"]
    return {"OFFSET_PT": ("L" if delta < 0 else "R") + vertical, "HORZ_OFFSET_OPT": 1,
            "USERDEF_OFFSET_YI": abs(delta), "USER_OFFSET_REF": 0, "VERT_OFFSET_OPT": 0}


def _polygon(g):
    # VALUE/GEN example uses centroid-relative coordinates (local y,z).
    cy, cz = g["cy_m"], g["cz_m"]
    loops = {"OUTER_POLYGON": [], "INNER_POLYGON": []}
    for ring in g["rings"]:
        pts = list(ring["points"])
        if pts[0] == pts[-1]:
            pts.pop()
        area2 = sum(a[0]*b[1]-a[1]*b[0] for a, b in zip(pts, pts[1:]+pts[:1]))
        if abs(area2) < 1e-12 and ring["hole"]:
            continue
        if (area2 < 0) != ring["hole"]:
            pts.reverse()
        loops["INNER_POLYGON" if ring["hole"] else "OUTER_POLYGON"].append({
            "VERTEX": [{"X": y-cy, "Y": z-cz} for y, z in pts]})
    points = [p for r in g["rings"] if not r["hole"] for p in r["points"]]
    ys, zs = zip(*points)
    stiff = {"AREA":g["area_m2"], "RYY":g["iy_m4"], "RZZ":g["iz_m4"],
             "CYP":max(ys)-cy, "CYM":cy-min(ys), "CZP":max(zs)-cz, "CZM":cz-min(zs)}
    return {**{k:v for k,v in loops.items() if v}, "STIFF":stiff,
            "DESIGN":{"YBAR":cy-min(ys),"ZBAR":cz-min(zs)}}


def native_strip_sections(g, records, cache):
    """Integrate straight-edged sections with two Gauss points per vertex interval.

    For fixed y, all material z-intervals have linear upper/lower boundaries
    between consecutive vertex y values. Area and both first/second moment
    integrands there have degree <=3. Each Gauss sample is measured by Civil
    as a native H x B solid rectangle with B equal to the quadrature weight.
    """
    edges = []
    ys = set()
    for ring in g["rings"]:
        pts = ring["points"]
        ys.update(p[0] for p in pts)
        edges.extend((a,b) for a,b in zip(pts,pts[1:]+pts[:1]) if a[0] != b[0])
    stations = sorted(ys)
    samples = []
    for a, b in zip(stations, stations[1:]):
        if b-a < 1e-8:
            continue
        width = (b-a)/2
        for loc in (-1/math.sqrt(3), 1/math.sqrt(3)):
            y = (a+b)/2 + width*loc
            cuts = sorted(p[1]+(q[1]-p[1])*(y-p[0])/(q[0]-p[0]) for p,q in edges
                          if min(p[0],q[0]) < y < max(p[0],q[0]))
            if len(cuts) % 2:
                raise ValueError("轮廓扫描线的交点不能成对闭合")
            for z0,z1 in zip(cuts[::2],cuts[1::2]):
                if z1-z0 < 1e-9:
                    continue
                dims = (round(z1-z0,12),round(width,12))
                if dims not in cache:
                    sid = max((int(k) for k in records),default=0)+1
                    cache[dims] = str(sid)
                    records[str(sid)] = {"SECT_NAME":f"Q{sid}", "SECTTYPE":"DBUSER",
                        "SECT_BEFORE":{"DATATYPE":2,"SHAPE":"SB","OFFSET_PT":"CC","OFFSET_CENTER":0,
                                       "SECT_I":{"vSIZE":[*dims]+[0]*8}}}
                samples.append([cache[dims], y, (z0+z1)/2])
    return samples


def independent_measurements(measures, response):
    rows = []
    for m in measures:
        data = []
        for sid, y, z in m["samples"]:
            record = response["SECTPROP"][sid]
            vals = {k:(float(v),u) for k,v,u in record["DATA"] if k in ("Area","Iyy")}
            if vals["Area"][1] != "m2" or vals["Iyy"][1] != "m4":
                raise ValueError(f"矩形积分截面 {sid} 的回读单位不匹配")
            data.append((vals["Area"][0],vals["Iyy"][0],y,z))
        area = sum(v[0] for v in data)
        if area <= 0:
            raise ValueError("积分截面面积为零")
        cy = sum(a*y for a,_,y,_ in data)/area
        cz = sum(a*z for a,_,_,z in data)/area
        values = {"area_m2":area, "iy_m4":sum(i+a*(z-cz)**2 for a,i,_,z in data),
                  "iz_m4":sum(a*(y-cy)**2 for a,_,y,_ in data)}
        errors = {k: abs(v/m[k]-1) for k,v in values.items()}
        rows.append({"name":m["name"], "samples":len(data), "cad":{k:m[k] for k in values},
                     "civil":values, "relative_errors":errors, "passed":max(errors.values()) <= 0.005})
    return rows


def geometry_sections(project, model, elements):
    templates = {s["id"]: s for s in model["sections"]}
    if project["schema"] != "bridge-doctor-v4":
        used = {e["section"] for e in elements}
        return [s for s in model["sections"] if s["id"] in used], elements
    seen, sections, members = {}, [], []
    for e in elements:
        template, g = _mid_geometry(e, templates)
        offset = _offset(template, g)
        if template["type"] == "rectangle":
            before = {"SHAPE": "SB", "DATATYPE": 2, "SECT_I": {"vSIZE": [g["height_m"], g["width_m"]] + [0]*8}}
            entry = {"SECTTYPE": "DBUSER", "SECT_BEFORE": before}
        else:
            before = {"SHAPE": "GEN", "SECT_I": _polygon(g)}
            entry = {"SECTTYPE": "VALUE", "CALC_OPT": True, "SECT_BEFORE": before}
        before.update(USE_SHEAR_DEFORM=True, USE_WARPING_EFFECT=False, **offset)
        identity = json.dumps(entry, sort_keys=True)
        if identity not in seen:
            sid = len(sections) + 1
            seen[identity] = sid
            entry["SECT_NAME"] = f"S{sid}-E{e['id']}"
            sections.append({"id": sid, "name": entry["SECT_NAME"], "midas": entry,
                             "area_m2": g["area_m2"], "iy_m4": g["iy_m4"], "iz_m4": g["iz_m4"]})
        members.append({**e, "section": seen[identity]})
    return sections, members


def compare_section_props(expected, response, geometry_only=False):
    seen = response.get("SECTPROP", {})
    for sid, target in expected.items():
        table = seen.get(sid, {})
        data = {str(row[0]).lower(): row[1:] for row in table.get("DATA", []) if len(row) >= 3}
        for prop in (("Area", "Iyy", "Izz") if geometry_only else ("Area", "Iyy", "Izz", "Asy", "Asz", "Ixx")):
            if prop.lower() not in data:
                raise ValueError(f"截面 {sid} 缺少 Civil 属性 {prop}")
            value, unit = data[prop.lower()][:2]
            correct_unit = "m4" if prop.startswith("I") else "m2"
            if str(unit).replace("^","").lower() != correct_unit:
                raise ValueError(f"截面 {sid} {prop} 返回单位 {unit}，预期 {correct_unit}")
            value = float(value)
            # Civil sectprop does not auto-compute shear/torsion (Asy/Asz/Ixx) for GEN
            # polygon sections (reads back 0); these are computed during analysis. Only
            # the primary bending properties Area/Iyy/Izz must read back positive.
            if not math.isfinite(value) or (value <= 0 and prop in ("Area", "Iyy", "Izz")):
                raise ValueError(f"截面 {sid} {prop} 未得到正的计算值")
            if value <= 0:
                continue
            if prop in target and not math.isclose(value, target[prop], rel_tol=0.005, abs_tol=5.1e-7):
                raise ValueError(f"截面 {sid} 的 {prop} 回读 {value:g} 与轮廓计算 {target[prop]:g} 不符")
