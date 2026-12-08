"""Build a straight continuous beam or retain the geometry of a Bridge Doctor export."""

from copy import deepcopy
from itertools import accumulate
import math

from .geometry import number, positive, rectangle_properties, polygon_properties


def _ids(records, name):
    ids = []
    for r in records:
        key = r.get("id")
        if type(key) is not int or key <= 0:
            raise ValueError(f"{name}编号必须为正整数")
        ids.append(key)
    if len(set(ids)) != len(ids):
        raise ValueError(f"{name}编号重复")
    return set(ids)


def _section(section):
    kind = section["type"]
    if kind in ("rectangle", "rectangular"):
        section.update(rectangle_properties(section["width_m"], section["height_m"]))
    elif "rings" in section:
        section.update(polygon_properties(section["rings"]))
    return section


def _bearing(support):
    """A pad in simple shear uses K=GA/t. Vertical compression needs tested E_eff."""
    stiffness = support.get("spring", [0]*6)
    if len(stiffness) != 6:
        raise ValueError("支座弹簧应提供六个全局自由度")
    spring = [number(x, "支座弹簧刚度") for x in stiffness]
    notes = []
    if "pad" in support:
        pad = support["pad"]
        area = positive(pad["area_m2"], "支座橡胶有效面积")
        t = positive(pad["rubber_thickness_m"], "橡胶层总厚")
        for axis, modulus in ((0, "shear_modulus_kN_m2"), (1, "shear_modulus_kN_m2"),
                              (2, "effective_compression_modulus_kN_m2")):
            if modulus in pad:
                if spring[axis]:
                    raise ValueError("同一自由度重复定义实测弹簧和橡胶层刚度")
                k = positive(pad[modulus], modulus) * area / t
                spring[axis] = k
                notes.append(f"{'XYZ'[axis]} 向 K = {pad[modulus]:g} × {area:g} / {t:g} = {k:g} kN/m")
    restraint = support.get("restraint", "000000")
    if not isinstance(restraint, str) or len(restraint) != 6 or set(restraint) - {"0","1"}:
        raise ValueError("支承约束按 DX DY DZ RX RY RZ 输入六位 0/1")
    if any(x < 0 or (x and flag == "1") for x, flag in zip(spring, restraint)):
        raise ValueError("支座刚度须非负，每个自由度只能指定约束或弹簧")
    return dict(support, spring=spring, restraint=restraint, stiffness_basis=notes)


def _rigid_body_rank(nodes, supports):
    """Rank of supported rigid-body motions. Normalize translations and rotations."""
    node_map = {n["id"]: n for n in nodes}
    rows = []
    length = max(1.0, *(abs(n[d]) for n in nodes for d in "xyz"))
    for support in supports:
        node = node_map[support["node"]]
        x, y, z = (node[d]/length for d in "xyz")
        directions = [[1,0,0,0,z,-y], [0,1,0,-z,0,x], [0,0,1,y,-x,0],
                      [0,0,0,1,0,0], [0,0,0,0,1,0], [0,0,0,0,0,1]]
        for d, (flag, spring) in enumerate(zip(support["restraint"], support["spring"])):
            if flag == "1" or spring > 0:
                rows.append(directions[d])
    rank = 0
    for col in range(6):
        pivot = next((i for i in range(rank, len(rows)) if abs(rows[i][col]) > 1e-9), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        pivot_row = rows[rank]
        for i in range(rank + 1, len(rows)):
            scale = rows[i][col] / pivot_row[col]
            rows[i] = [a - scale*b for a,b in zip(rows[i], pivot_row)]
        rank += 1
    return rank


def _build_straight(p):
    spans = [positive(s, "跨径") for s in p["spans"]]
    if not spans:
        raise ValueError("至少需要一跨")
    end = sum(spans)
    axes = [0.0, *accumulate(spans)]
    mesh = p.get("mesh", {})
    h = positive(mesh.get("max_length_m", 2), "最大单元长")
    hsup = min(h, positive(mesh.get("support_length_m", 1), "支点区最大单元长"))
    zone = number(mesh.get("support_zone_m", 2), "支点加密范围")
    if zone < 0:
        raise ValueError("支点加密范围不能为负")
    anchors = {}

    def station(x):
        x = number(x, "里程")
        if not 0 <= x <= end + 1e-8:
            raise ValueError(f"里程 {x} 超出主梁范围 0–{end:g} m")
        return round(min(end, x), 9)

    def mark(x, label):
        key = station(x)
        anchors.setdefault(key, []).append(str(label))
        return key

    for a, b in zip(axes, axes[1:]):
        mark(a, "跨界")
        mark((a+b)/2, "跨中")
    mark(end, "梁端")
    for record in p.get("feature_points", []):
        mark(record["station_m"], record.get("name", "构造变化"))
    for support in p["supports"]:
        x = mark(support["station_m"], support.get("name", "支点"))
        mark(max(0, x-zone), "支点加密界")
        mark(min(end, x+zone), "支点加密界")
    for item in p.get("connections", []):
        mark(item["station_m"], "连接节点")

    sections = [_section(deepcopy(s)) for s in p["sections"]]
    ids = _ids(sections, "截面")
    material_ids = _ids(p["materials"], "材料")
    zones = p.get("section_zones")
    if zones is None and len(sections) == 1:
        zones = [{"start_m": 0, "end_m": end, "section_id": sections[0]["id"]}]
    if not zones:
        raise ValueError("多截面主梁需要 section_zones 指定各段截面")
    zones = sorted(zones, key=lambda r: r["start_m"])
    previous = 0.0
    for seg in zones:
        a, b = mark(seg["start_m"], "截面起点"), mark(seg["end_m"], "截面终点")
        if a != previous or a >= b or seg["section_id"] not in ids:
            raise ValueError("截面分段须连续覆盖整梁且引用有效截面")
        previous = b
    if previous != station(end):
        raise ValueError("截面分段未覆盖梁端")
    for section in sections:
        if section.get("material_id") not in material_ids:
            raise ValueError(f"截面 {section['id']} 材料编号无效")
    for bar in p["reinforcement"]:
        if bar.get("section_id") not in ids:
            raise ValueError("钢筋引用的截面不存在")
        a,b = mark(bar["start_m"], "钢筋起点"),mark(bar["end_m"], "钢筋截断")
        positive(bar["diameter_mm"], "钢筋直径")
        if a >= b or type(bar.get("count")) is not int or bar["count"] < 1:
            raise ValueError("钢筋需有效范围和正整数根数")
    for tendon in p["tendons"]:
        points = tendon.get("points", [])
        if points and len(points) < 2:
            raise ValueError("钢束控制点数不足")
        for pt in points:
            mark(pt["x"], "钢束控制点")
            number(pt["y"], "钢束 y")
            number(pt["z"], "钢束 z")
        if any(a["x"] >= b["x"] for a,b in zip(points, points[1:])):
            raise ValueError("纵向钢束点应按里程递增")
    for case in p["load_cases"]:
        for field in ("station_m", "start_m", "end_m"):
            if field in case:
                mark(case[field], "荷载边界")
    critical = sorted(anchors)
    supports_x = [s["station_m"] for s in p["supports"]]
    stations = [0.0]
    for a,b in zip(critical, critical[1:]):
        near = any(abs((a+b)/2-s) <= zone for s in supports_x)
        n = max(1, math.ceil((b-a)/(hsup if near else h) - 1e-10))
        if len(stations) + n > 50000:
            raise ValueError("离散超过 50000 个节点，请检查长度单位及网格密度")
        stations.extend(round(a+(b-a)*i/n, 9) for i in range(1,n+1))
    if any(b <= a for a,b in zip(stations, stations[1:])):
        raise ValueError("生成零长单元，请检查里程精度")
    nodes = [{"id":i,"x":x,"y":0,"z":0,"station_m":x,"label":" / ".join(anchors.get(x, []))}
             for i,x in enumerate(stations,1)]
    lookup = {n["x"]: n["id"] for n in nodes}
    section_map = {s["id"]: s for s in sections}
    elements, izone = [], 0
    for i, (a,b) in enumerate(zip(stations, stations[1:]),1):
        if izone < len(zones)-1 and (a+b)/2 >= zones[izone]["end_m"]:
            izone += 1
        sec = section_map[zones[izone]["section_id"]]
        elements.append({"id":i, "i":i,"j":i+1, "section":sec["id"],"material":sec["material_id"],
                         "start_m":a, "end_m":b, "member":"主梁"})
    connections, connected = [], {}
    for item in p.get("connections", []):
        x = station(item["station_m"])
        off = [number(v, "连接偏心距") for v in item["offset_m"]]
        if len(off) != 3 or not any(off):
            raise ValueError("连接偏置应给出三个分量且长度大于零")
        if item["type"] not in ("rigid", "elastic"):
            raise ValueError("仅支持刚性臂或线性弹性连接")
        k = []
        if item["type"] == "elastic":
            k = [number(n, "连接局部刚度") for n in item["stiffness"]]
            if len(k) != 6 or min(k)<0 or max(k)==0:
                raise ValueError("弹性连接须定义六个非负局部刚度")
        j = len(nodes)+1
        nodes.append({"id":j, "x":x+off[0], "y":off[1], "z":off[2], "station_m":x, "label":"支座连接点"})
        connections.append(dict(item, i=lookup[x], j=j, stiffness=k, angle_deg=number(item.get("angle_deg",0),"连接转角")))
        connected[item["id"]] = (x,j)
    supports = []
    for item in p["supports"]:
        s = _bearing(item)
        x = station(s["station_m"])
        s["node"] = lookup[x]
        if "connection_id" in s:
            link = connected.get(s["connection_id"])
            if not link or link[0] != x:
                raise ValueError("支座连接编号或里程与连接定义不符")
            s["node"] = link[1]
        supports.append(s)
    issues = list(p.get("issues", []))
    if _rigid_body_rank(nodes,supports) != 6:
        issues.append("当前支承不能约束六个整体刚体自由度")
    return dict(nodes=nodes, elements=elements, sections=sections, supports=supports, connections=connections,
                issues=issues)


def build_model(project):
    try:
        if project.get("schema") in ("bridge-doctor-v4","designer-directory/1","famidas-euro/1"):
            return {k:project[k] for k in ("nodes","elements","sections","materials","reinforcement","tendons",
                                            "supports","connections","issues","load_cases")}
        for group in ("supports", "reinforcement", "tendons", "connections"):
            _ids(project.get(group, []), group)
        built = _build_straight(project)
        return dict(built, materials=project["materials"], reinforcement=project["reinforcement"],
                    tendons=project["tendons"], load_cases=project["load_cases"])
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"建模数据缺失或格式不符：{exc}") from None
