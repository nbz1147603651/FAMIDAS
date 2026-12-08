# -*- coding: utf-8 -*-
"""核实报告中的若干断言：Lua 运行时、DB4BridgeDesigner 技术栈、模块分类计数、PDB 分布。"""
import collections
import json
import os
import re
import sys

sys.argv = ["x", "a", "b"]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
from peinfo import PE  # noqa: E402

BASE = r"D:\Program Files\Tonghao\方案设计师V2026企业版"
OUT = r"D:\VScode_mac\FAMIDAS\架构分析"

print("=" * 60)
print("1) Lua 运行时证据")
print("=" * 60)
# 1a. 导出符号里是否有 lua_/luaL_ 符号
lua_sym = collections.Counter()
dump = os.path.join(OUT, "导出符号")
for fn in os.listdir(dump):
    p = os.path.join(dump, fn)
    try:
        txt = open(p, encoding="utf-8", errors="replace").read()
    except Exception:
        continue
    for m in re.findall(r"\b(luaL?_[A-Za-z_]+|luaopen_\w+)", txt):
        lua_sym[(fn, m)] += 1
print("导出符号中 lua* 符号种类：%d" % len(lua_sym))
for (fn, s), c in lua_sym.most_common(15):
    print("  %-28s %-24s x%d" % (fn, s, c))

# 1b. 二进制里是否出现 lua 相关字符串 / 导入 lua 库
lua_str_hits = []
for root, dirs, files in os.walk(BASE):
    if root.count("\\") - BASE.count("\\") >= 2:
        dirs[:] = []
    for fn in files:
        if os.path.splitext(fn)[1].lower() not in (".dll", ".exe", ".pyd"):
            continue
        p = os.path.join(root, fn)
        try:
            pe = PE(p)
        except Exception:
            continue
        if not pe.ok:
            pe.close()
            continue
        try:
            imps = [i.lower() for i in pe.imports()]
            if any("lua" in i for i in imps):
                lua_str_hits.append((os.path.relpath(p, BASE), "imports", [i for i in imps if "lua" in i]))
            mm = pe.mm
            for needle in (b"lua_pcall", b"luaL_newstate", b"luaL_loadfile", b".lua"):
                if mm.find(needle) >= 0:
                    lua_str_hits.append((os.path.relpath(p, BASE), needle.decode(), ""))
                    break
        finally:
            pe.close()
print("\n二进制中出现 lua 痕迹的模块：%d" % len(lua_str_hits))
for r, k, extra in lua_str_hits[:25]:
    print("  %-42s %s %s" % (r, k, extra))

print()
print("=" * 60)
print("2) DB4BridgeDesigner.exe")
print("=" * 60)
p = os.path.join(BASE, "DB4BridgeDesigner", "DB4BridgeDesigner.exe")
pe = PE(p)
print("arch=%s sections=%d" % ("x64" if pe.machine == 0x8664 else hex(pe.machine), pe.nsec))
print("section names: %s" % ", ".join(s["name"] for s in pe.sections))
print("managed=%s packed=%s" % (pe.is_managed(), pe.packed()))
print("pdb=%s" % pe.pdb_path())
imps = pe.imports()
print("imports(%d): %s" % (len(imps), ", ".join(sorted(imps))))
n, _ = pe.exports()
print("exports=%d" % len(n))
pe.close()

print()
print("=" * 60)
print("3) 模块分类计数（排除自研后）")
print("=" * 60)
data = json.load(open(os.path.join(OUT, "pe_模块清单.json"), encoding="utf-8"))
mods = data["modules"]


def is_own(m):
    p = (m.get("pdb") or "").lower()
    return any(k in p for k in ("bridgedesigner", "tonghao", "mywork", "thbim", "commonmodules"))


own = [m for m in mods if is_own(m)]
rest = [m for m in mods if not is_own(m)]
oda = [m for m in rest if re.match(r"^(TB_|TG_|TD_|TV_|Tr|Ac[0-9A-Za-z]|Aec|Bcf|COBie|Db[A-Z]|Dg[A-Z]|"
                                   r"ThreadPool|ATEXT|WipeOut|Visualize|Xml2|zipio|xmlio|TrXml|"
                                   r"CenterObjects|Asdk|AutoSurf|Bim2|Dgn2|Vsf2|Acis2|Win[A-Z])",
                                   os.path.basename(m["path"]))
       or m["path"].lower().endswith((".tx", ".txr", ".txv"))]
print("总模块 %d；自研 %d；其余 %d" % (len(mods), len(own), len(rest)))
print("其余中 ODA/Teigha 风格 %d；其他第三方 %d" % (len(oda), len(rest) - len(oda)))
print("其余模块按目录：")
for d, c in collections.Counter(os.path.dirname(m["path"]) or "." for m in rest).most_common(12):
    print("  %-30s %d" % (d, c))

print()
print("=" * 60)
print("4) PDB 文件分布")
print("=" * 60)
cnt = collections.Counter()
for root, dirs, files in os.walk(BASE):
    for fn in files:
        if fn.lower().endswith(".pdb"):
            cnt[os.path.relpath(root, BASE)] += 1
for d, c in cnt.most_common():
    print("  %-40s %d" % (d, c))

print()
print("=" * 60)
print("5) 导入数极低的可疑模块（可能加壳/自解压）")
print("=" * 60)
low = [m for m in mods if len(m.get("imports", [])) <= 5 and m.get("size", 0) > 2 * 1048576]
for m in sorted(low, key=lambda x: -x["size"])[:15]:
    print("  %-46s %.1fMB imports=%d sections=%d" % (
        m["path"], m["size"] / 1048576, len(m.get("imports", [])),
        len(m.get("sections", []))))
