# -*- coding: utf-8 -*-
"""从 BDN 内部 OLE 流里抽取可读字符串，判断里面有几座桥 / 几个项目 / 多少构件。

只读；产物写到 output/bdn/。
"""
import os
import re
import json
import collections

import olefile

OUT = r"D:\VScode_mac\FAMIDAS\output\bdn"
DUMP = os.path.join(OUT, "bdn_strings.txt")

ASCII_RE = re.compile(rb"[\x20-\x7e]{4,}")
UTF16_RE = re.compile(rb"(?:[\x20-\x7e]\x00|[\x00-\xff][\x4e-\x9f]){3,}")


def decode_utf16(raw):
    out = []
    for m in UTF16_RE.finditer(raw):
        try:
            out.append(m.group(0).decode("utf-16-le", "ignore"))
        except Exception:  # noqa: BLE001
            pass
    return out


def strings_of(raw):
    a = [m.group(0).decode("ascii", "ignore") for m in ASCII_RE.finditer(raw)]
    return a, decode_utf16(raw)


KEYWORDS = [
    "桥", "梁", "墩", "台", "跨", "幅", "桩", "承台", "系梁", "盖梁",
    "项目", "方案", "模板", "钢束", "支座", "伸缩缝", "桥面", "路线", "平曲线", "竖曲线",
    "等高通用箱梁", "桩柱式桥台", "薄壁桥台", "金银岛", "KOH", "NOREA", "MEKONG",
]


def main():
    lines = []
    summary = {}
    for name in sorted(os.listdir(OUT)):
        if not name.lower().endswith((".bdn", ".sjf", ".tsn", ".exp")):
            continue
        path = os.path.join(OUT, name)
        if not olefile.isOleFile(path):
            continue
        lines.append("#" * 100)
        lines.append(f"# FILE {name}")
        with olefile.OleFileIO(path) as ole:
            entries = ole.listdir(streams=True, storages=False)
            summary[name] = len(entries)
            for entry in entries:
                spath = "/".join(entry)
                try:
                    raw = ole.openstream(entry).read()
                except Exception as exc:  # noqa: BLE001
                    lines.append(f"\n## {spath}  <read error {exc}>")
                    continue
                a, u = strings_of(raw)
                lines.append(f"\n## {spath}  size={len(raw)}  ascii={len(a)} utf16={len(u)}")
                # 只保留有信息量的字符串
                keep_a = [s for s in a if not s.startswith("....")][:400]
                keep_u = [s for s in u if len(s.strip()) >= 2][:400]
                if keep_a:
                    lines.append("  [ascii] " + " | ".join(keep_a[:200]))
                if keep_u:
                    lines.append("  [utf16] " + " | ".join(keep_u[:200]))
                hits = collections.Counter()
                for s in a + u:
                    for kw in KEYWORDS:
                        if kw in s:
                            hits[kw] += 1
                if hits:
                    lines.append("  [kw] " + ", ".join(f"{k}={v}" for k, v in hits.most_common()))
    with open(DUMP, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print("dump ->", DUMP, "lines=", len(lines))
    print("stream counts:", summary)


if __name__ == "__main__":
    main()
