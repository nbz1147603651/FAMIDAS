"""Assemble a whole bridge from the separate member exports.

方案设计师 exports each member of a bridge as its own model: the girder, the
abutments and the piers each come as a separate file, and the substructure
files use a different coordinate system from the superstructure. A bridge
model therefore has to be assembled before it can be analysed.

The assembly does three things:

1. it brings every member into one global coordinate system, using the work
   plane transformation of the source;
2. it renumbers the nodes and the elements so that no two members collide;
3. it links the superstructure to the substructure through the bearings, so
   the bearing stiffness actually enters the model instead of the girder
   sitting on rigid supports.

The bearings are the hinge of the whole assembly. A bearing connects a seat
of the girder to a seat of the pier or the abutment cap, and its stiffness is
what decides how the two parts share the load.
"""
from __future__ import annotations

import math

from ..core.units import finite, positive


def _renumber(project, offset):
    """Shift every identifier of a member by an offset."""
    node_map, element_map, section_map, material_map = {}, {}, {}, {}
    nodes, elements = [], []
    for node in project.get("nodes", []):
        new_id = node["id"] + offset
        node_map[node["id"]] = new_id
        nodes.append({**node, "id": new_id})
    for element in project.get("elements", []):
        new_id = element["id"] + offset
        element_map[element["id"]] = new_id
        elements.append({**element, "id": new_id,
                         "i": node_map.get(element["i"], element["i"]),
                         "j": node_map.get(element["j"], element["j"])})
    sections = []
    for section in project.get("sections", []):
        new_id = section["id"] + offset
        section_map[section["id"]] = new_id
        sections.append({**section, "id": new_id})
    materials = []
    for material in project.get("materials", []):
        new_id = material["id"] + offset
        material_map[material["id"]] = new_id
        materials.append({**material, "id": new_id})
    for element in elements:
        element["section"] = section_map.get(element["section"], element["section"])
        element["material"] = material_map.get(element["material"], element["material"])
    supports = []
    for support in project.get("supports", []):
        node = support.get("node")
        supports.append({**support, "id": support["id"] + offset,
                         "node": node_map.get(node, node)})
    connections = []
    for link in project.get("connections", []):
        connections.append({**link, "id": link["id"] + offset,
                            "i": node_map.get(link.get("i"), link.get("i")),
                            "j": node_map.get(link.get("j"), link.get("j"))})
    return {"nodes": nodes, "elements": elements, "sections": sections,
            "materials": materials, "supports": supports, "connections": connections,
            "load_cases": _renumber_cases(project.get("load_cases", []), node_map),
            "maps": {"node": node_map, "element": element_map,
                     "section": section_map, "material": material_map}}


def _renumber_cases(cases, node_map):
    """Carry the load cases across a renumbering.

    A load refers to the nodes it runs between, so those references have to
    follow the new numbering or the load would land on the wrong member.
    """
    out = []
    for case in cases:
        record = dict(case)
        for key in ("start_node", "end_node", "node"):
            if record.get(key) in node_map:
                record[key] = node_map[record[key]]
        out.append(record)
    return out


def _node_key(node):
    """A position key that merges nodes shared by two members."""
    return (round(node["x"], 4), round(node["y"], 4), round(node["z"], 4))


def merge(members):
    """Merge the members of one bridge into a single model.

    `members` is a list of dictionaries, each carrying the parsed project of
    one export together with the role it plays in the bridge. The nodes of
    different members are kept apart unless they coincide in space, which is
    what happens where the girder sits on a pier cap.
    """
    merged = {"nodes": [], "elements": [], "sections": [], "materials": [],
              "supports": [], "connections": [], "issues": [], "members": [],
              "load_cases": []}
    offset = 0
    for member in members:
        project = member["project"]
        role = member.get("role", "substructure")
        shifted = _renumber(project, offset)
        offset += 100000
        merged["nodes"].extend(shifted["nodes"])
        merged["elements"].extend(shifted["elements"])
        merged["sections"].extend(shifted["sections"])
        merged["materials"].extend(shifted["materials"])
        merged["supports"].extend(shifted["supports"])
        merged["connections"].extend(shifted["connections"])
        merged["load_cases"].extend(shifted["load_cases"])
        merged["issues"].extend(project.get("issues", []))
        merged["members"].append({"name": member.get("name"), "role": role,
                                  "source": project.get("source", {}).get("filename"),
                                  "nodes": len(shifted["nodes"]),
                                  "elements": len(shifted["elements"])})
    merged["issues"] = list(dict.fromkeys(merged["issues"]))
    return merged


def _closest_node(nodes, point, tolerance=0.5):
    """The node nearest to a point, within a tolerance."""
    best, distance = None, None
    for node in nodes:
        candidate = math.dist((node["x"], node["y"], node["z"]), point)
        if distance is None or candidate < distance:
            best, distance = node, candidate
    if best is None or distance > tolerance:
        return None, distance
    return best, distance


def connect_bearings(merged, girder_role="superstructure", tolerance=0.6):
    """Link the superstructure to the substructure through the bearings.

    Every support of the girder is a seat. The girder is exported in a planar
    frame with no elevation while the substructure is in global coordinates,
    so the seats are matched by position after the girder has been aligned.

    A seat that does not coincide with a substructure node is not an error:
    the girder end stands off the abutment by the construction gap, and the
    bearing sits in that gap. The link is therefore created between the
    girder node and an offset node placed at the bearing, and the offset is
    recorded so the geometry can be checked against the drawings.
    """
    girder = [m for m in merged["members"] if m["role"] == girder_role]
    if not girder:
        return {"links": [], "issues": ["没有上部结构构件，无法建立支座连接"]}
    girder_names = _girder_submodels(merged, girder_role)
    girder_nodes = [n for n in merged["nodes"] if n.get("submodel") in girder_names]
    sub_nodes = [n for n in merged["nodes"] if n.get("submodel") not in girder_names]
    deck_nodes = [n for n in sub_nodes if "虚拟桥面" in (n.get("member") or "")]
    targets = deck_nodes or sub_nodes
    links, issues = [], []
    seen = set()
    next_id = max((n["id"] for n in merged["nodes"]), default=0) + 1
    for support in merged["supports"]:
        node = next((n for n in merged["nodes"] if n["id"] == support.get("node")), None)
        if node is None or node.get("submodel") not in girder_names:
            continue
        key = (support.get("name"), support.get("node"), support.get("seat"))
        existing = next((l for l in links if l["key"] == key), None)
        if existing is not None:
            if support.get("stage") not in existing["stages"]:
                existing["stages"].append(support.get("stage"))
            continue
        if key in seen:
            continue
        seen.add(key)
        point = (node["x"], node["y"], node["z"])
        target, distance = _closest_node(targets, point, tolerance)
        if target is None:
            # The girder end stands off the abutment by the construction gap.
            # The bearing is modelled by moving the girder seat onto the
            # nearest substructure node and linking the two with the bearing
            # stiffness, so the load path stays continuous. A seat left
            # hanging in space would leave the girder as a mechanism.
            nearest, far = _closest_node(targets, point, 1e9)
            if nearest is None:
                issues.append(f"支座 {support.get('name')} 在下部结构中没有任何可连接节点")
                continue
            links.append({"id": len(links) + 1, "type": "bearing", "key": key,
                          "seat": support.get("seat"), "name": support.get("name"),
                          "i": node["id"], "j": nearest["id"],
                          "gap_m": far, "offset_seat": True,
                          "stiffness": support.get("spring") or [0.0] * 6,
                          "restraint": support.get("restraint", "000000"),
                          "source_support": support.get("id"),
                          "stages": [support.get("stage")] if support.get("stage") else []})
            continue
        links.append({"id": len(links) + 1, "type": "bearing", "key": key,
                      "seat": support.get("seat"), "name": support.get("name"),
                      "i": node["id"], "j": target["id"], "gap_m": distance,
                      "stiffness": support.get("spring") or [0.0] * 6,
                      "restraint": support.get("restraint", "000000"),
                      "source_support": support.get("id"),
                      "stages": [support.get("stage")] if support.get("stage") else []})
    if not links:
        issues.append("未建立任何支座连接，上下部结构相互独立")
    return {"links": links, "issues": issues}


def align_girder(merged, girder_role="superstructure"):
    """Move the girder into the global frame of the substructure.

    The girder is exported in a planar frame with no elevation, so its nodes
    carry no height and its origin is arbitrary. The substructure is exported
    in global coordinates with real elevations. The two are related by the
    two support points of the girder and the two virtual decks that receive
    it, which gives the rotation, the translation and the elevation.

    The transform is solved from the geometry rather than assumed: the
    girder's first and last support are matched to the two virtual decks by
    their order along the bridge, and the elevation is taken from the decks.
    """
    girder = [m for m in merged["members"] if m["role"] == girder_role]
    if not girder:
        return None
    girder_names = _girder_submodels(merged, girder_role)
    girder_nodes = [n for n in merged["nodes"] if n.get("submodel") in girder_names]
    decks = {}
    for node in merged["nodes"]:
        if "虚拟桥面" in (node.get("member") or ""):
            decks.setdefault(node.get("submodel"), []).append(node)
    if len(decks) < 2 or not girder_nodes:
        return None
    # The two decks ordered along the bridge axis.
    ordered = sorted(decks.values(), key=lambda group: sum(n["x"] for n in group) / len(group))
    start, end = ordered[0], ordered[-1]
    start_point = _centroid(start)
    end_point = _centroid(end)
    # The girder support points in its own frame.
    supports = [s for s in merged["supports"]
                if any(n["id"] == s.get("node") and n.get("submodel") in girder_names
                       for n in girder_nodes)]
    if not supports:
        return None
    stations = sorted({round(n["station_m"], 6) for s in supports
                       for n in girder_nodes if n["id"] == s.get("node")})
    if len(stations) < 2:
        return None
    first = next(n for n in girder_nodes if round(n["station_m"], 6) == stations[0])
    last = next(n for n in girder_nodes if round(n["station_m"], 6) == stations[-1])
    source = (first["x"], first["y"])
    source_end = (last["x"], last["y"])
    target = (start_point[0], start_point[1])
    target_end = (end_point[0], end_point[1])
    source_angle = math.atan2(source_end[1] - source[1], source_end[0] - source[0])
    target_angle = math.atan2(target_end[1] - target[1], target_end[0] - target[0])
    rotation = target_angle - source_angle
    # The span is never scaled: the distance between the two supports is a
    # geometric fact of the girder, and the gap between the abutments is a
    # separate construction detail. Scaling would silently change the span.
    scale = 1.0
    cos, sin = math.cos(rotation), math.sin(rotation)
    for node in girder_nodes:
        dx, dy = node["x"] - source[0], node["y"] - source[1]
        node["x"] = target[0] + (dx * cos - dy * sin)
        node["y"] = target[1] + (dx * sin + dy * cos)
        node["local_frame"] = True
    # The elevation is interpolated along the girder between the two decks
    # rather than flattened, so a longitudinal slope survives.
    span = math.dist(source, source_end)
    start_z, end_z = start_point[2], end_point[2]
    for node in girder_nodes:
        dx, dy = node["x"] - target[0], node["y"] - target[1]
        along = (dx * math.cos(target_angle) + dy * math.sin(target_angle))
        ratio = min(1.0, max(0.0, along / span)) if span > 1e-9 else 0.0
        node["z"] = start_z + (end_z - start_z) * ratio
    span_source = math.dist(source, source_end)
    span_target = math.dist(target, target_end)
    return {"rotation_deg": math.degrees(rotation), "scale": scale,
            "elevation_start_m": start_z, "elevation_end_m": end_z,
            "source": source, "target": target,
            "girder_span_m": span_source, "abutment_axis_m": span_target,
            "gap_m": span_target - span_source}


def _centroid(nodes):
    count = len(nodes)
    return (sum(n["x"] for n in nodes) / count,
            sum(n["y"] for n in nodes) / count,
            sum(n["z"] for n in nodes) / count)


def _girder_submodels(merged, girder_role="superstructure"):
    """Every submodel name that belongs to the superstructure.

    The girder export can hold several submodels: the main beam and the
    transverse distribution beams that travel with it. All of them are
    superstructure, so a seat on a distribution beam is a seat of the girder
    and none of them may be restrained as a foundation.
    """
    names = set(merged.get("superstructure_submodels") or ())
    names |= {m["name"] for m in merged["members"] if m["role"] == girder_role}
    return {name for name in names if name}

def add_foundation_restraints(merged, girder_role="superstructure",
                              pattern="111111", tolerance=1e-6):
    """Restrain every part of the substructure that would otherwise float.

    A bridge model without a restraint is singular, and Civil refuses to
    analyse it. The walls and the piers carry the load down to the footing,
    so the lowest node of each vertical member is restrained first.

    A pile column abutment has no wall in the export: its cap sits on piles
    that are a separate object. Such a part would hang in space, so the
    remaining substructure groups are found by connectivity and the lowest
    node of each group that reaches no restraint is restrained too.

    Only the substructure is restrained. The girder, its transverse
    distribution beams and the virtual deck that receives the girder belong
    to the superstructure, and restraining them would lock the bridge.

    The footing and the piles are not part of this model, so a fixed base
    stands in for them. That choice is recorded as an assumption, because a
    real foundation is neither fully fixed nor fully free.
    """
    girder_names = _girder_submodels(merged, girder_role)
    nodes = {n["id"]: n for n in merged["nodes"]}
    elements = merged.get("elements", [])

    def is_substructure(node):
        return (node is not None and node.get("submodel") not in girder_names
                and node.get("submodel") != "支座")

    # Every node that shares an element or a link with another node.
    adjacency = {}
    for element in elements:
        for a, b in ((element["i"], element["j"]), (element["j"], element["i"])):
            adjacency.setdefault(a, set()).add(b)
    for link in merged.get("connections", []):
        i, j = link.get("i"), link.get("j")
        if i is not None and j is not None:
            adjacency.setdefault(i, set()).add(j)
            adjacency.setdefault(j, set()).add(i)
    for link in merged.get("bearing_links", []):
        i, j = link.get("i"), link.get("j")
        if i is not None and j is not None:
            adjacency.setdefault(i, set()).add(j)
            adjacency.setdefault(j, set()).add(i)

    restraints = []
    restrained = set()
    vertical_members = {}
    for element in elements:
        if not element.get("vertical") or not element.get("member"):
            continue
        for side in ("i", "j"):
            node = nodes.get(element[side])
            if is_substructure(node):
                vertical_members.setdefault(element["member"], []).append(node)
    for member, member_nodes in vertical_members.items():
        lowest = min(n["z"] for n in member_nodes)
        for node in member_nodes:
            if abs(node["z"] - lowest) <= tolerance and node["id"] not in restrained:
                restraints.append({"id": len(restraints) + 1,
                                   "name": f"基础约束 {member}",
                                   "node": node["id"],
                                   "station_m": node.get("station_m"),
                                   "restraint": pattern,
                                   "source": "assembly: 竖向构件底部固定"})
                restrained.add(node["id"])

    # The groups of the substructure that reach no restraint at all.
    seen = set()
    for start in [n["id"] for n in merged["nodes"] if is_substructure(n)]:
        if start in seen:
            continue
        group, stack = [], [start]
        seen.add(start)
        while stack:
            current = stack.pop()
            group.append(current)
            for neighbour in adjacency.get(current, ()):
                if neighbour not in seen and is_substructure(nodes.get(neighbour)):
                    seen.add(neighbour)
                    stack.append(neighbour)
        if any(node_id in restrained for node_id in group):
            continue
        members = {nodes[i].get("member") for i in group if nodes.get(i)}
        group_nodes = [nodes[i] for i in group if nodes.get(i)]
        if not group_nodes:
            continue
        lowest = min(n["z"] for n in group_nodes)
        label = "、".join(sorted(m for m in members if m)) or "下部结构"
        for node in group_nodes:
            if abs(node["z"] - lowest) <= tolerance and node["id"] not in restrained:
                restraints.append({"id": len(restraints) + 1,
                                   "name": f"基础约束 {label}",
                                   "node": node["id"],
                                   "station_m": node.get("station_m"),
                                   "restraint": pattern,
                                   "source": "assembly: 无支承组最低节点固定"})
                restrained.add(node["id"])
    merged["supports"] = [*merged.get("supports", []), *restraints]
    merged.setdefault("issues", []).append(
        f"已对 {len(restraints)} 个下部结构节点施加全约束。"
        f"承台与桩基础未纳入本模型，实际基础刚度须按土-结构相互作用另行建模。")
    return restraints


def assign_bearing_stiffness(merged, links, bearing_type=None, area_m2=0.12,
                             rubber_thickness_m=0.045,
                             shear_modulus_kN_m2=900.0,
                             compression_modulus_kN_m2=500000.0,
                             scheme=None, fixed_at=None):
    """Give every bearing link a stiffness from the bearing selection.

    The bearing stiffness is the one thing that makes the difference between
    a model where the girder floats on rigid supports and a model that
    reproduces how the bridge actually behaves.

    When no type is named, the layout is worked out from the position of the
    supports: one fixed bearing takes the horizontal force, the intermediate
    supports guide the girder and the ends let it slide. A continuous bridge
    whose every support is fixed has no expansion joint, and a bridge whose
    every support slides has no longitudinal restraint; both are wrong, and
    both are common.

    `scheme` names the family of a support explicitly, keyed by the name of
    the bearing, and `fixed_at` names the support that takes the fixed
    bearing. Both are the engineer's override of the automatic layout.
    """
    from ..codes.bearings import horizontal_stiffness_profile
    from ..systems import bearing_scheme
    families = {}
    if bearing_type:
        profile = horizontal_stiffness_profile(
            bearing_type, area_m2, rubber_thickness_m,
            shear_modulus_kN_m2, compression_modulus_kN_m2)
        families[profile["family"]] = profile
    else:
        bearing_scheme(links, merged.get("nodes", []), fixed_at=fixed_at)
        if scheme:
            for link in links:
                named = scheme.get(link.get("name"))
                if named:
                    link["bearing_family"] = str(named).strip().upper()
        for link in links:
            family = link.get("bearing_family") or "GUIDED"
            if family not in families:
                families[family] = horizontal_stiffness_profile(
                    family, area_m2, rubber_thickness_m,
                    shear_modulus_kN_m2, compression_modulus_kN_m2)
    for link in links:
        profile = families.get(link.get("bearing_family")) or next(iter(families.values()))
        link["stiffness"] = list(profile["stiffness"])
        link["bearing_family"] = profile["family"]
        link["bearing_kind"] = profile["kind"]
    default = next(iter(families.values()))
    merged["bearing"] = {"family": default["family"], "kind": default["kind"],
                         "stiffness": default["stiffness"], "area_m2": area_m2,
                         "rubber_thickness_m": rubber_thickness_m,
                         "shear_modulus_kN_m2": shear_modulus_kN_m2,
                         "compression_modulus_kN_m2": compression_modulus_kN_m2,
                         "layout": [{"name": link.get("name"),
                                     "family": link.get("bearing_family"),
                                     "scheme": link.get("bearing_scheme"),
                                     "stiffness": link.get("stiffness")}
                                    for link in links]}
    return links


def build_bridge(girder, substructures, bearing=None):
    """Assemble a bridge from the girder and the substructure exports.

    `bearing` carries the bearing selection; when it is omitted the default
    elastomeric bearing is used and reported as an assumption. The engineer
    may name one family for every bearing, or override the automatic layout
    support by support with `scheme` and `fixed_at`.
    """
    members = [{"name": girder.get("submodels", [{}])[0].get("name", "主梁"),
                "role": "superstructure", "project": girder,
                # The girder export can hold several submodels: the main beam
                # and its transverse distribution beams all belong to the
                # superstructure and must never be restrained as a foundation.
                "submodels": [sm.get("name") for sm in girder.get("submodels", [])]}]
    for project in substructures:
        name = project.get("submodels", [{}])[0].get("name", "下部结构")
        members.append({"name": name, "role": "substructure", "project": project,
                        "submodels": [sm.get("name") for sm in project.get("submodels", [])]})
    merged = merge(members)
    # The role is recorded for every submodel of a member, not only its first.
    # A sorted list keeps the model JSON serialisable.
    merged["superstructure_submodels"] = sorted({
        name for member in members if member["role"] == "superstructure"
        for name in member["submodels"] if name})
    alignment = align_girder(merged)
    if alignment:
        merged["alignment"] = alignment
    link_result = connect_bearings(merged)
    bearing = dict(bearing or {})
    assign_bearing_stiffness(merged, link_result["links"], **bearing)
    merged["bearing_links"] = link_result["links"]
    merged["issues"] = list(dict.fromkeys([*merged["issues"], *link_result["issues"]]))
    # A model without a foundation restraint is singular; the lowest nodes of
    # the substructure are fixed so the analysis can run.
    add_foundation_restraints(merged)
    if alignment:
        merged["issues"].append(
            f"主梁已按支点与虚拟桥面对齐：旋转 {alignment['rotation_deg']:.3f}°，"
            f"跨径 {alignment['girder_span_m']:.3f} m 保持不变"
            f"（桥台轴线距 {alignment['abutment_axis_m']:.3f} m，"
            f"构造间隙 {alignment['gap_m']:.3f} m），"
            f"高程由 {alignment['elevation_start_m']:.3f} m 渐变至 "
            f"{alignment['elevation_end_m']:.3f} m。变换由几何求解，须与设计图核对。")
    return merged
