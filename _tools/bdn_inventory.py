# -*- coding: utf-8 -*-
"""直接解析 BDN（不加载任何厂商 DLL）：验证"清单级"可解析性。

BDN = ZIP 外壳；内层 <name>.bdn 是 OLE 复合文档；其中 P1Manager 流是 MFC CArchive 对象图
（0xFFFF + schema + 类名 标记，字符串为 GBK）。

本脚本只读，产物写到 <work>/bdn_inventory.json。
用法: python bdn_inventory.py <xxx.bdn> [输出目录]
"""
import io
import json
import os
import re
import sys
import zipfile

import olefile

GBK_RE = re.compile(rb"(?:[\xb0-\xf7][\xa1-\xfe]){2,}")
ASCII_RE = re.compile(rb"[\x20-\x7e]{4,}")
CLASS_RE = re.compile(rb"C[PT][0-9]_[A-Za-z0-9_]{2,40}")
TAG_RE = re.compile(rb"\xff\xff")

KEYS = ("桥", "幅", "梁", "台", "墩", "桩", "承台", "系梁", "盖梁", "路线", "项目", "方案")


def _safe_size(ole, entry):
    """storage（目录）没有大小，返回 None；stream 返回字节数。"""
    try:
        return ole.get_size(entry)
    except Exception:
        return None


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
    src = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else os.path.dirname(os.path.abspath(src))
    print("=== 外层 ZIP ===")
    z = zipfile.ZipFile(src)
    for i in z.infolist():
        print("  %-22s %10d  compress=%d" % (i.filename, i.file_size, i.compress_type))
    inner_name = [n for n in z.namelist() if n.lower().endswith(".bdn")][0]
    inner = z.read(inner_name)
    print("内层 %s: %d 字节, OLE=%s" % (inner_name, len(inner), olefile.isOleFile(io.BytesIO(inner))))

    ole = olefile.OleFileIO(io.BytesIO(inner))
    entries = ole.listdir(streams=True, storages=True)
    print("=== 内层 OLE 条目 %d 个 ===" % len(entries))
    for e in sorted(entries, key=lambda x: (len(x), x)):
        path = "/".join(e)
        try:
            size = ole.get_size(e)
        except Exception:
            size = "-"
        print("  %-46s %10s" % (path, size))

    target = None
    for cand in (["P1Manager"], ["P1MANAGER"], ["p1manager"]):
        if ole.exists(cand):
            target = cand
            break
    if target is None:
        for e in entries:
            if "p1manager" in "/".join(e).lower():
                target = e
                break
    print("=== P1Manager 流: %s ===" % ("/".join(target) if target else "未找到"))
    raw = ole.openstream(target).read() if target else b""
    print("  长度 %d 字节；0xFFFF 类标记 %d 处" % (len(raw), len(TAG_RE.findall(raw))))

    classes = sorted(set(m.group(0).decode("ascii") for m in CLASS_RE.finditer(raw)))
    print("=== 对象图类名（C?_*）%d 个 ===" % len(classes))
    for c in classes[:80]:
        print("   ", c)

    hits = gbk_strings(raw)
    counter = {}
    for _off, s in hits:
        counter[s] = counter.get(s, 0) + 1
    print("=== GBK 串：%d 处 / %d 个不同 ===" % (len(hits), len(counter)))
    print("--- 含结构关键字的 GBK 串 ---")
    for s, c in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])):
        if any(k in s for k in KEYS):
            print("  %4d  %s" % (c, s))

    known = ["左幅", "右幅", "等高通用箱梁1", "等高通用箱梁2",
             "桩柱式桥台2", "桩柱式桥台4", "薄壁桥台1", "薄壁桥台3"]
    print("=== 与 GUI 已导出 JSON 的名称对照 ===")
    for k in known:
        print("  %-14s 出现 %d 次" % (k, counter.get(k, 0)))

    ascii_hits = sorted(set(m.group(0).decode("ascii") for m in ASCII_RE.finditer(raw)))
    print("=== 前 40 个 ASCII 串 ===")
    for s in ascii_hits[:40]:
        print("   ", s[:100])

    report = {
        "source": src,
        "zip_entries": [[i.filename, i.file_size] for i in z.infolist()],
        "ole_entries": [["/".join(e), _safe_size(ole, e)] for e in entries],
        "p1manager_size": len(raw),
        "class_tag_count": len(TAG_RE.findall(raw)),
        "classes": classes,
        "gbk_distinct": len(counter),
        "gbk_hits": len(hits),
        "gbk_keyed": {s: c for s, c in counter.items() if any(k in s for k in KEYS)},
        "known_name_hits": {k: counter.get(k, 0) for k in known},
    }
    out = os.path.join(outdir, "bdn_inventory.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("report ->", out)


if __name__ == "__main__":
    main()
