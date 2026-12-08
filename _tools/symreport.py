# -*- coding: utf-8 -*-
"""从 pe_模块清单.json 里提炼：
1) PDB 路径 -> 还原源码工程目录结构
2) 关键模块的导出符号 -> 还原 C++ 命名空间/类/方法结构（MSVC 修饰名轻量反修饰）
"""
import collections
import json
import os
import re
import sys

SRC_JSON = sys.argv[1]
OUT = sys.argv[2]

KEY = ["bridgeDesigner.exe", "BWDesign.dll", "GWBase.dll", "THDesignLib.dll",
       "BridgeDataCore.dll", "BWInterface.dll", "THControl.dll", "AWP1P.dll",
       "THStructureAlgorithm.dll", "DrawingBase.dll", "BWObject.dll",
       "BridgeCalculation.dll", "DBModelScript.dll", "THDataWarehouse.dll",
       "ACADLL.dll", "ACADAdaptor.dll"]


def demangle(name):
    """MSVC 修饰名 -> 可读形式（尽力而为）。"""
    if not name.startswith("?"):
        return name
    body = name[1:]
    parts = body.split("@")
    func = parts[0]
    scopes = []
    for p in parts[1:]:
        if p == "":
            break
        scopes.append(p)
    # 去掉模板参数噪声，保留可读部分
    def clean(s):
        s = re.sub(r"\?\$", "", s)
        s = re.sub(r"@", "::", s)
        return s
    if scopes:
        return "%s::%s" % ("::".join(reversed([clean(s) for s in scopes])), clean(func))
    return clean(func)


def main():
    data = json.load(open(SRC_JSON, encoding="utf-8"))
    mods = data["modules"]

    # ---------------- 1. PDB 路径还原源码树
    pdb = collections.Counter()
    for m in mods:
        p = m.get("pdb") or ""
        if p:
            pdb[p] += 1
    # 归一化：去掉盘符与末尾文件名，保留目录
    dirs = collections.Counter()
    for p, c in pdb.items():
        d = os.path.dirname(p)
        dirs[d] += c
    lines = ["# 由 PDB 路径还原的源码工程结构\n",
             "- 来源：各 PE 模块调试目录中的 CodeView(RSDS) 记录",
             "- PDB 条目：%d；不同目录：%d\n" % (len(pdb), len(dirs)),
             "## 目录（按出现模块数降序）\n",
             "| 源码目录 | 模块数 |", "|---|---|"]
    for d, c in dirs.most_common():
        lines.append("| `%s` | %d |" % (d, c))

    # 按工程名归组（取倒数第二级目录名）
    proj = collections.defaultdict(list)
    for p in pdb:
        parts = re.split(r"[\\/]", p)
        if len(parts) >= 3:
            proj[parts[-2]].append(os.path.basename(p))
    lines.append("\n## 按工程（PDB 所在目录名）归组\n")
    for k in sorted(proj, key=lambda x: -len(proj[x])):
        files = sorted(set(proj[k]))
        lines.append("- **%s**（%d 个模块）：%s" % (
            k, len(files), "、".join("`%s`" % f for f in files[:14]) +
            (" 等" if len(files) > 14 else "")))

    with open(os.path.join(OUT, "源码工程结构_由PDB还原.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # ---------------- 2. 关键模块导出符号
    by_path = {m["path"]: m for m in mods}
    out = ["# 关键模块导出符号（MSVC 修饰名轻量反修饰）\n",
           "说明：导出符号反映各模块对外暴露的类与函数，是还原架构的主要依据。\n"]
    for k in KEY:
        m = by_path.get(k)
        if not m:
            continue
        names = m.get("exports_sample") or []
        out.append("\n## %s\n" % k)
        out.append("- 大小 %.1f MB，架构 %s，导出 %d（样本 %d），导入 %d 个 DLL" % (
            m.get("size", 0) / 1048576, m.get("arch"), m.get("export_count", 0),
            len(names), len(m.get("imports", []))))
        if m.get("pdb"):
            out.append("- PDB：`%s`" % m["pdb"])
        # 命名空间/类频次
        cls = collections.Counter()
        for n in names:
            d = demangle(n)
            if "::" in d:
                cls[d.rsplit("::", 1)[0]] += 1
        if cls:
            out.append("- 主要类/命名空间（按导出数）：")
            for c, n in cls.most_common(25):
                out.append("  - `%s` × %d" % (c, n))
        out.append("- 导出符号样本：")
        for n in names[:80]:
            out.append("  - `%s`" % demangle(n))

    with open(os.path.join(OUT, "关键模块导出符号.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")

    print("pdb=%d dirs=%d keymods=%d" % (len(pdb), len(dirs), len(KEY)))


if __name__ == "__main__":
    main()
