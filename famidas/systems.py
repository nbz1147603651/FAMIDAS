"""Recognise the structural system of a bridge and model it accordingly.

方案设计师 knows which structural system a bridge uses, because the engineer
picked it when the design was made. The export does not carry that choice in
a readable form, but it does carry the names of the components, and those
names are the ones of the designer modules:

* the superstructure: 等高通用箱梁, 变高箱梁（悬浇）, T梁, 小箱梁, 空心板;
* the piers: 柱式墩, L形盖梁柱式墩, T型盖梁柱式墩, 倒T盖梁柱式墩, 墙式墩,
  花瓶墩;
* the abutments: 桩柱台, 肋板台, 薄壁台, 板凳台, 扶壁台;
* the foundations: 承台桩基础, 桩柱式基础, 桩间系梁.

This module reads those names, says which system the bridge is, and returns
the modelling defaults that follow from it: the bearing layout along the
bridge, the restraint pattern of each support, and the checks that have to be
run. The workbench uses it to explain the model to the engineer and to pick
the right defaults instead of asking for every parameter one by one.
"""
from __future__ import annotations

import math


#: The superstructure systems of the designer.
SUPERSTRUCTURES = {
    "PSC_BOX_GIRDER": {
        "label": "预应力混凝土等高箱梁",
        "keywords": ("通用箱梁", "等高箱梁", "箱梁"),
        "analysis_model": "梁格模型",
        "bearing_layout": "连续梁：固定支座 + 导向支座 + 伸缩支座",
        "checks": ["上部结构压弯", "抗剪", "预应力", "支座", "桥面板横向分布"],
    },
    "PSC_BOX_CANTILEVER": {
        "label": "预应力混凝土变高箱梁（悬臂浇筑）",
        "keywords": ("变高箱梁", "悬浇", "悬臂浇筑"),
        "analysis_model": "梁格模型 + 施工阶段",
        "bearing_layout": "连续梁：固定支座 + 导向支座 + 伸缩支座",
        "checks": ["上部结构压弯", "抗剪", "预应力", "施工阶段", "支座"],
    },
    "PSC_SMALL_BOX": {
        "label": "预应力混凝土小箱梁",
        "keywords": ("小箱梁",),
        "analysis_model": "单梁模型",
        "bearing_layout": "简支：一端固定，一端伸缩",
        "checks": ["上部结构压弯", "抗剪", "预应力", "支座"],
    },
    "PC_T_GIRDER": {
        "label": "预应力混凝土 T 梁",
        "keywords": ("T梁", "T 梁"),
        "analysis_model": "单梁模型",
        "bearing_layout": "简支：一端固定，一端伸缩",
        "checks": ["上部结构压弯", "抗剪", "预应力", "支座", "横向分布"],
    },
    "RC_HOLLOW_SLAB": {
        "label": "钢筋混凝土空心板",
        "keywords": ("空心板", "板梁", "空心"),
        "analysis_model": "单梁模型",
        "bearing_layout": "简支：一端固定，一端伸缩",
        "checks": ["上部结构压弯", "抗剪", "支座", "横向分布"],
    },
    "STEEL_GIRDER": {
        "label": "钢梁（组合或非组合）",
        "keywords": ("钢梁", "钢板梁", "组合梁", "钢箱"),
        "analysis_model": "单梁模型",
        "bearing_layout": "简支：一端固定，一端伸缩",
        "checks": ["钢梁强度", "稳定", "支座"],
    },
}

#: The pier systems of the designer.
PIERS = {
    "PIER_COLUMN": {
        "label": "柱式墩",
        "keywords": ("柱式墩", "圆柱墩", "矩形墩"),
        "bearing_count": 2,
        "restraint": "111110",
    },
    "PIER_CAP_L": {
        "label": "L 形盖梁柱式墩",
        "keywords": ("L形盖梁", "L 形盖梁"),
        "bearing_count": 2,
        "restraint": "111110",
    },
    "PIER_CAP_T": {
        "label": "T 型盖梁柱式墩",
        "keywords": ("T型盖梁", "T 型盖梁"),
        "bearing_count": 2,
        "restraint": "111110",
    },
    "PIER_CAP_INVERTED_T": {
        "label": "倒 T 形盖梁柱式墩",
        "keywords": ("倒T盖梁", "倒 T 盖梁"),
        "bearing_count": 2,
        "restraint": "111110",
    },
    "PIER_WALL": {
        "label": "墙式墩",
        "keywords": ("墙式墩",),
        "bearing_count": 2,
        "restraint": "111110",
    },
    "PIER_VASE": {
        "label": "花瓶墩",
        "keywords": ("花瓶墩",),
        "bearing_count": 2,
        "restraint": "111110",
    },
}

#: The abutment systems of the designer.
ABUTMENTS = {
    "ABUTMENT_PILE_COLUMN": {
        "label": "桩柱台",
        "keywords": ("桩柱台", "桩柱式桥台"),
        "bearing_count": 1,
        "restraint": "111110",
    },
    "ABUTMENT_RIB": {
        "label": "肋板台",
        "keywords": ("肋板台", "肋板"),
        "bearing_count": 1,
        "restraint": "111110",
    },
    "ABUTMENT_THIN_WALL": {
        "label": "薄壁台（可代替重力台）",
        "keywords": ("薄壁台", "薄壁桥台", "薄壁"),
        "bearing_count": 1,
        "restraint": "111110",
    },
    "ABUTMENT_BENCH": {
        "label": "板凳台",
        "keywords": ("板凳台", "板凳"),
        "bearing_count": 1,
        "restraint": "111110",
    },
    "ABUTMENT_COUNTERFORT": {
        "label": "扶壁台",
        "keywords": ("扶壁台", "扶壁"),
        "bearing_count": 1,
        "restraint": "111110",
    },
}

#: The foundation systems of the designer.
FOUNDATIONS = {
    "FOUNDATION_PILE_CAP": {
        "label": "承台桩基础",
        "keywords": ("承台桩", "承台"),
        "checks": ["单桩竖向承载力", "群桩承载力", "群桩沉降", "承台冲切"],
    },
    "FOUNDATION_PILE_COLUMN": {
        "label": "桩柱式基础",
        "keywords": ("桩柱式基础",),
        "checks": ["单桩竖向承载力", "群桩承载力", "桩身承载力"],
    },
    "FOUNDATION_PILE_TIE": {
        "label": "桩间系梁",
        "keywords": ("系梁",),
        "checks": ["系梁承载力"],
    },
}

#: The name of the module that decides whether a pier column is built at all.
PILE_COLUMN_LIMIT = ("桩柱一体",)


def _match(text, catalogue):
    """The catalogue entry whose keywords appear in the text.

    The longest keyword wins, so that a name that carries more than one word
    is not read as the more general one: 「变高箱梁」 is a cantilever box girder
    and not a constant depth one.
    """
    candidates = []
    for key, entry in catalogue.items():
        for word in entry["keywords"]:
            if word in text:
                candidates.append((len(word), key, entry, word))
    if not candidates:
        return None, None, None
    _, key, entry, word = max(candidates, key=lambda item: item[0])
    return key, entry, word


def recognise_superstructure(names):
    """The superstructure system of a bridge, from the names of its members."""
    text = " ".join(str(name) for name in names)
    key, entry, word = _match(text, SUPERSTRUCTURES)
    if key is None:
        return {"key": "UNKNOWN", "label": "未识别的上部结构体系",
                "reasons": ["构件名称中未找到已知体系关键词"], "checks": []}
    return {"key": key, "label": entry["label"],
            "reasons": [f"构件名称含「{word}」"],
            "analysis_model": entry["analysis_model"],
            "bearing_layout": entry["bearing_layout"],
            "checks": list(entry["checks"])}


def recognise_substructure(names):
    """The pier, abutment and foundation systems of a bridge."""
    piers, abutments, foundations = [], [], []
    for name in names:
        text = str(name)
        key, entry, word = _match(text, PIERS)
        if key:
            piers.append({"key": key, "label": entry["label"], "member": text,
                          "reasons": [f"构件名称含「{word}」"],
                          "bearing_count": entry["bearing_count"],
                          "restraint": entry["restraint"]})
            continue
        key, entry, word = _match(text, ABUTMENTS)
        if key:
            abutments.append({"key": key, "label": entry["label"], "member": text,
                              "reasons": [f"构件名称含「{word}」"],
                              "bearing_count": entry["bearing_count"],
                              "restraint": entry["restraint"]})
            if key == "ABUTMENT_PILE_COLUMN":
                # A pile column abutment carries its own piles, so the
                # foundation of the bridge is known even when no separate
                # foundation member was exported.
                foundation_entry = FOUNDATIONS["FOUNDATION_PILE_COLUMN"]
                foundations.append({"key": "FOUNDATION_PILE_COLUMN",
                                    "label": foundation_entry["label"],
                                    "member": text,
                                    "reasons": ["桩柱台构件自带桩基"],
                                    "checks": list(foundation_entry["checks"])})
            continue
        key, entry, word = _match(text, FOUNDATIONS)
        if key:
            foundations.append({"key": key, "label": entry["label"], "member": text,
                                "reasons": [f"构件名称含「{word}」"],
                                "checks": list(entry["checks"])})
            continue
    return piers, abutments, foundations


def recognise(bridge):
    """Recognise the whole structural system of an assembled bridge."""
    members = bridge.get("members", [])
    names = [m.get("name", "") for m in members]
    girder_names = [m.get("name", "") for m in members
                    if m.get("role") == "superstructure"]
    sub_names = [m.get("name", "") for m in members
                 if m.get("role") != "superstructure"]
    superstructure = recognise_superstructure(girder_names or names)
    piers, abutments, foundations = recognise_substructure(sub_names)
    gaps = []
    if superstructure["key"] == "UNKNOWN":
        gaps.append("上部结构体系未识别，荷载模型与横向分布须由工程师指定")
    if not piers and not abutments:
        gaps.append("未识别到桥墩或桥台体系，下部结构约束与支座布置须人工确认")
    return {"superstructure": superstructure, "piers": piers,
            "abutments": abutments, "foundations": foundations,
            "gaps": gaps,
            "checks": sorted({check for group in (superstructure.get("checks", []),
                                                  *(f.get("checks", []) for f in foundations))
                              for check in group})}


def bearing_scheme(links, nodes, fixed_at=None, fixed_family="FIXED",
                   guided_family="GUIDED", expansion_family="POT"):
    """Assign a bearing family to every support line of a bridge.

    A continuous girder is not held at every support: one support takes the
    horizontal force, the others let the girder slide. Modelling every
    support with the same bearing is the most common mistake in a bridge
    model, because it either restrains the expansion joint or leaves the
    structure without a longitudinal restraint.

    The fixed bearing goes to the support with the highest seat, which is
    where the horizontal force of a continuous girder ends up; the remaining
    supports become guided, and the two ends become expansion bearings. A
    two support bridge keeps one fixed bearing and one expansion bearing.
    """
    station = {}
    for node in nodes:
        station[node["id"]] = node
    entries = []
    for link in links:
        node = station.get(link.get("i"))
        if node is None:
            continue
        entries.append((node.get("x", 0.0), node.get("z", 0.0), link))
    if not entries:
        return []
    entries.sort(key=lambda item: item[0])
    if fixed_at is not None:
        fixed_index = next((index for index, item in enumerate(entries)
                            if item[2].get("name") == fixed_at or item[2].get("id") == fixed_at),
                           None)
    elif len(entries) == 1:
        fixed_index = 0
    else:
        # The support with the highest seat takes the horizontal force.
        fixed_index = max(range(len(entries)), key=lambda index: entries[index][1])
    for index, (_, _, link) in enumerate(entries):
        if index == fixed_index:
            family = fixed_family
        elif index in (0, len(entries) - 1) and len(entries) > 2:
            family = expansion_family
        else:
            family = guided_family
        link["bearing_family"] = family
        link["bearing_scheme"] = ("固定" if family == fixed_family else
                                   "导向" if family == guided_family else "伸缩")
    return entries


def as_dict(bridge):
    """The recognised system, ready to be serialised for the front end."""
    result = recognise(bridge)
    result["members"] = [{"name": m.get("name"), "role": m.get("role")}
                         for m in bridge.get("members", [])]
    return result
