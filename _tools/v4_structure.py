# -*- coding: utf-8 -*-
"""解剖桥博 V4 导出 JSON 的字段结构，找出节点/单元/连接到底存在哪些键里。

只读；输出写到 output/v4_structure/。
"""
import json
import os
import sys

ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
OUT = r"D:\VScode_mac\FAMIDAS\output\v4_structure"

FILES = [
    r"左幅\2 静力计算\等高通用箱梁1.json",
    r"左幅\2 静力计算\薄壁桥台1-静力计算模型.json",
    r"左幅\2 静力计算\桩柱式桥台2-静力计算模型.json",
]


def describe(obj, depth=0, path="", out=None, maxdepth=4):
    out = out if out is not None else []
    pad = "  " * depth
    if isinstance(obj, dict):
        out.append(f"{pad}{path or '<root>'} : dict[{len(obj)}]")
        if depth >= maxdepth:
            out.append(f"{pad}  ...")
            return out
        for k, v in obj.items():
            describe(v, depth + 1, str(k), out, maxdepth)
    elif isinstance(obj, list):
        out.append(f"{pad}{path} : list[{len(obj)}]")
        if not obj:
            return out
        if depth >= maxdepth:
            out.append(f"{pad}  ...")
            return out
        # 只展开第一个元素
        describe(obj[0], depth + 1, f"{path}[0]", out, maxdepth)
    else:
        s = repr(obj)
        if len(s) > 90:
            s = s[:90] + "..."
        out.append(f"{pad}{path} = {s}")
    return out


def key_index(obj, prefix="", acc=None, depth=0):
    """收集所有键路径 -> (类型, 元素数)"""
    acc = acc if acc is not None else {}
    if depth > 8:
        return acc
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else k
            t = type(v).__name__
            n = len(v) if isinstance(v, (list, dict, str)) else None
            acc.setdefault(p, set()).add((t, n))
            key_index(v, p, acc, depth + 1)
    elif isinstance(obj, list):
        for item in obj[:3]:
            key_index(item, prefix + "[]", acc, depth + 1)
    return acc


def main():
    os.makedirs(OUT, exist_ok=True)
    for rel in FILES:
        path = os.path.join(ROOT, rel)
        with open(path, "rb") as fh:
            data = json.load(fh)
        name = os.path.basename(path)
        lines = [f"### {rel}  ({os.path.getsize(path)} bytes)"]
        lines += describe(data, maxdepth=3)
        lines.append("")
        lines.append("### 所有键路径（类型, 长度）")
        idx = key_index(data)
        for p in sorted(idx):
            vals = ", ".join(f"{t}[{n}]" if n is not None else t for t, n in sorted(idx[p], key=str))
            lines.append(f"  {p}  ->  {vals}")
        txt = os.path.join(OUT, name.replace(".json", "") + ".structure.txt")
        with open(txt, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        print("wrote", txt, "lines=", len(lines))


if __name__ == "__main__":
    main()
