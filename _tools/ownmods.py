# -*- coding: utf-8 -*-
"""全量导出自研模块（PDB 指向同豪 BridgeDesigner 源码树）的导出符号，并统计标识符词表。

用法: python ownmods.py <安装目录> <输出目录>
"""
import collections
import json
import os
import re
import struct
import sys
import mmap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from peinfo import PE  # noqa: E402

SRC = sys.argv[1]
OUT = sys.argv[2]
OWN_MARK = ("BridgeDesigner", "Tonghao", "MyWork", "thbim", "CommonModules")

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
# MSVC 修饰名里表示构造/析构/运算符的记号
NOISE = {"QEAA", "QEBA", "UEAA", "UEBA", "PEAV", "PEBD", "QEAY", "QEAE", "UEAY",
         "UEAE", "QEBAPEAV", "UEBAPEAV", "QEAAPEAV", "UEAAPEAV", "XZ", "XH",
         "HPEAV", "PEAV", "AEBV", "SA", "SB", "SI", "SL", "SK", "SM", "SN"}


def main():
    dump_dir = os.path.join(OUT, "导出符号")
    os.makedirs(dump_dir, exist_ok=True)

    own = []
    for root, dirs, files in os.walk(SRC):
        depth = root.count("\\") - SRC.rstrip("\\").count("\\")
        if depth >= 2:
            dirs[:] = []
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".dll", ".exe", ".tx", ".txr", ".txv"):
                continue
            full = os.path.join(root, fn)
            try:
                pe = PE(full)
            except Exception:
                continue
            if not pe.ok:
                pe.close()
                continue
            try:
                pdb = pe.pdb_path()
                if not any(k.lower() in pdb.lower() for k in OWN_MARK):
                    continue
                names, _ = pe.exports()
                rel = os.path.relpath(full, SRC).replace("\\", "/")
                own.append({"path": rel, "pdb": pdb, "size": os.path.getsize(full),
                            "exports": names, "imports": pe.imports(),
                            "arch": "x64" if pe.machine == 0x8664 else "x86"})
            finally:
                pe.close()

    vocab = collections.Counter()
    per_mod = {}
    for m in own:
        base = os.path.basename(m["path"])
        with open(os.path.join(dump_dir, base + ".txt"), "w", encoding="utf-8") as f:
            f.write("# %s\n# PDB: %s\n# exports: %d\n\n" % (m["path"], m["pdb"], len(m["exports"])))
            for n in m["exports"]:
                f.write(n + "\n")
        local = collections.Counter()
        for n in m["exports"]:
            for t in IDENT.findall(n):
                if t in NOISE or len(t) < 4:
                    continue
                local[t] += 1
                vocab[t] += 1
        per_mod[base] = local

    lines = ["# 自研模块导出符号 · 标识符词表\n",
             "- 判定依据：PDB 路径含 %s" % " / ".join(OWN_MARK),
             "- 自研模块数：%d；导出符号总数：%d；不同标识符：%d\n"
             % (len(own), sum(len(m["exports"]) for m in own), len(vocab)),
             "## 全局高频标识符（前 200）\n",
             "| 标识符 | 出现次数 |", "|---|---|"]
    for t, c in vocab.most_common(200):
        lines.append("| `%s` | %d |" % (t, c))

    lines.append("\n## 各模块规模与代表类名\n")
    lines.append("| 模块 | 大小MB | 导出数 | 导入DLL | 高频标识符（前 12） |")
    lines.append("|---|---|---|---|---|")
    for m in sorted(own, key=lambda x: -len(x["exports"])):
        base = os.path.basename(m["path"])
        top = "、".join("`%s`" % t for t, _ in per_mod[base].most_common(12))
        lines.append("| `%s` | %.1f | %d | %d | %s |" % (
            base, m["size"] / 1048576, len(m["exports"]), len(m["imports"]), top))

    with open(os.path.join(OUT, "自研模块_标识符词表.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    with open(os.path.join(OUT, "自研模块_清单.json"), "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in m.items() if k != "exports"} for m in own],
                  f, ensure_ascii=False, indent=1)

    print("own=%d exports=%d vocab=%d" % (len(own), sum(len(m["exports"]) for m in own), len(vocab)))


if __name__ == "__main__":
    main()
