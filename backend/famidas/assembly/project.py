"""Build the whole bridge from a 方案设计师 component calculation directory.

A component calculation directory holds one export per member: the girder and
the abutments of each carriageway. This module discovers the members, groups
them into bridges and assembles each bridge, so a whole project can be built
without naming the files by hand.

The grouping follows the directory layout, which is how the designer
organises a project: one folder per carriageway, and inside it the girder and
the substructure members.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..source import import_project
from .bridge import build_bridge

#: A member whose name contains one of these words is a superstructure member.
SUPERSTRUCTURE_HINTS = ("箱梁", "主梁", "T梁", "板梁", "空心板", "钢梁", "小箱梁")


def _is_superstructure(project):
    """Whether an export describes a superstructure member."""
    names = [sm.get("name", "") for sm in project.get("submodels", [])]
    names.append(project.get("name", ""))
    return any(hint in name for name in names for hint in SUPERSTRUCTURE_HINTS)


def _is_girder_only(project):
    """Whether an export holds only girder submodels.

    A girder export can also carry the transverse distribution beams, which
    are still superstructure. An export that holds a pier or an abutment
    submodel is substructure.
    """
    submodels = project.get("submodels", [])
    if not submodels:
        return False
    first = submodels[0].get("name", "")
    return any(hint in first for hint in SUPERSTRUCTURE_HINTS)


def discover(directory):
    """Find every member export under a component calculation directory.

    Returns a list of bridges, each a dictionary with the girder project, the
    substructure projects and the carriageway they belong to.
    """
    root = Path(directory)
    if not root.is_dir():
        raise ValueError(f"构件计算目录不存在：{directory}")
    groups = {}
    for path in sorted(root.rglob("*.json")):
        if "静力计算" not in str(path):
            continue
        try:
            project = import_project(path.name, path.read_bytes())
        except (ValueError, KeyError, TypeError, UnicodeError) as exc:
            groups.setdefault(path.parent.parent.name, {"errors": []})["errors"].append(
                f"{path.name}: {exc}")
            continue
        # The carriageway is the folder above "2 静力计算".
        carriageway = path.parent.parent.name
        group = groups.setdefault(carriageway, {"girder": None, "substructures": [],
                                                "errors": []})
        if _is_girder_only(project):
            if group["girder"] is None:
                group["girder"] = project
            else:
                group["substructures"].append(project)
        else:
            group["substructures"].append(project)
    bridges = []
    for carriageway, group in groups.items():
        if group.get("girder") is None:
            group["errors"].append("未找到上部结构构件")
            bridges.append({"carriageway": carriageway, "bridge": None,
                            "errors": group["errors"]})
            continue
        bridge = build_bridge(group["girder"], group["substructures"])
        bridges.append({"carriageway": carriageway, "bridge": bridge,
                        "errors": group["errors"]})
    return bridges


def summarise(bridges):
    """A short report of what was discovered and assembled."""
    lines = []
    for entry in bridges:
        bridge = entry["bridge"]
        if bridge is None:
            lines.append(f"{entry['carriageway']}：未能组装，"
                         f"{'；'.join(entry['errors'])}")
            continue
        members = "、".join(f"{m['name']}({m['role'][:4]})" for m in bridge["members"])
        lines.append(
            f"{entry['carriageway']}：节点 {len(bridge['nodes'])}，"
            f"单元 {len(bridge['elements'])}，截面 {len(bridge['sections'])}，"
            f"材料 {len(bridge['materials'])}，支座连接 {len(bridge['bearing_links'])}，"
            f"基础约束 {len([s for s in bridge['supports'] if s.get('source','').startswith('assembly')])}"
            f"｜构件：{members}")
        for issue in entry["errors"]:
            lines.append(f"    读取失败：{issue}")
    return "\n".join(lines)
