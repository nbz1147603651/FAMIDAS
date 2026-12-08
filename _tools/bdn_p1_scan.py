# -*- coding: utf-8 -*-
"""从 BDN 的 P1Manager（MFC CArchive）里抽取 GBK 中文串，统计桥/桥幅/构件/项目线索。

只读；产物写到 output/bdn/。
"""
import os
import re
import json
import collections

import olefile

OUT = r"D:\VScode_mac\FAMIDAS\output\bdn"
BDN = os.path.join(OUT, "20260901.bdn")

# MFC CString：1 字节长度前缀（<0xFF）或 0xFF + 2 字节长度；这里宽松匹配 GBK 双字节串
GBK_RE = re.compile(rb"(?:[\xb0-\xf7][\xa1-\xfe]){2,}")
ASCII_RE = re.compile(rb"[\x20-\x7e]{6,}")


def gbk_strings(raw):
    out = []
    for m in GBK_RE.finditer(raw):
        try:
            s = m.group(0).decode("gbk")
        except UnicodeDecodeError:
            continue
        out.append((m.start(), s))
    return out


def main():
    with olefile.OleFileIO(BDN) as ole:
        raw = ole.openstream(["P1Manager"]).read()
        names = ["/".join(e) for e in ole.listdir(streams=True, storages=False)]
    print("P1Manager size", len(raw), "streams", len(names))

    hits = gbk_strings(raw)
    counter = collections.Counter(s for _, s in hits)
    print("distinct gbk strings:", len(counter), "total:", len(hits))

    keys = ("桥", "幅", "项目", "梁", "台", "墩", "桩", "承台", "系梁", "盖梁", "路线", "方案", "模板")
    print("\n=== 含关键字的 GBK 串（出现次数） ===")
    for s, c in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])):
        if any(k in s for k in keys):
            print(f"  {c:>4}  {s}")

    print("\n=== 含桥名/项目名的 ASCII 串 ===")
    acounter = collections.Counter(m.group(0).decode("ascii") for m in ASCII_RE.finditer(raw))
    for s, c in sorted(acounter.items(), key=lambda kv: (-kv[1], kv[0]))[:60]:
        if any(k in s for k in ("KOH", "NOREA", "MEKONG", "Bridge", "BRIDGE", "Project", "PROJECT", "2026", "2015")):
            print(f"  {c:>4}  {s[:110]}")

    print("\n=== 流名里的对象 ID / 项目 ===")
    for n in sorted(names):
        if any(k in n for k in ("项目", "模板", "图纸", "属性", "骨架", "钢束", "桥梁", "桥幅")):
            print("  ", n)

    report = {
        "p1manager_size": len(raw),
        "stream_count": len(names),
        "gbk_distinct": len(counter),
        "gbk_total": len(hits),
        "gbk_top": [[s, c] for s, c in counter.most_common(200)],
    }
    with open(os.path.join(OUT, "bdn_p1manager_strings.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("\nreport ->", os.path.join(OUT, "bdn_p1manager_strings.json"))


if __name__ == "__main__":
    main()
