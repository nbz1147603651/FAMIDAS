# -*- coding: utf-8 -*-
"""在方案设计师安装目录中定位「桥博V4 JSON 导出」的实现位置。

只读扫描：安装目录不写入任何内容。
用法: python v4locate.py [root]
输出: 每个命中文件 + 命中的模式 + 次数 + 首个偏移
"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else r"D:\Program Files\Tonghao\方案设计师V2026企业版"

PATS = {
    "nodesInGJ": b"nodesInGJ",
    "modelRelations": b"modelRelations",
    "m_tendonList": b"m_tendonList",
    "coordValuetable": b"coordValuetable",
    "paramDataTable": b"paramDataTable",
    "qiaobo_gbk": b"\xc7\xc5\xb2\xa9",          # 桥博 (GBK)
    "qiaobo_u16": "桥博".encode("utf-16-le"),
    "P1Manager": b"P1Manager",
    "bdn_ext": b".bdn",
    "QiaoBoV4_gbk": "桥博V4".encode("gbk", "ignore"),
    "json_export_u16": "导出桥博".encode("utf-16-le"),
    "json_export_gbk": "导出桥博".encode("gbk", "ignore"),
}

EXTS = {
    ".dll", ".exe", ".lua", ".xml", ".json", ".txt", ".ini", ".cfg",
    ".dat", ".tsn", ".sjf", ".exp", ".acc", ".htm", ".html", ".js", ".csv", ".mdb",
    ".pdb", ".lib", ".h", ".cpp", ".tpl", ".sql",
}

MAX_SIZE = 400 * 1024 * 1024


def scan(path):
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    if size == 0 or size > MAX_SIZE:
        return None
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    hits = {}
    for name, pat in PATS.items():
        c = data.count(pat)
        if c:
            hits[name] = (c, data.find(pat))
    return hits or None


def main():
    results = []
    nfiles = 0
    for dirpath, dirnames, filenames in os.walk(ROOT):
        # 跳过明显无关的大目录
        dirnames[:] = [d for d in dirnames if d.lower() not in {"osgplugins-3.6.4", "osgplugins-3.6.5", "gdal-data", "fonts", "texture", "image", "icons", "start_page"}]
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in EXTS:
                continue
            nfiles += 1
            p = os.path.join(dirpath, fn)
            hits = scan(p)
            if hits:
                results.append((p, hits))
    print(f"scanned files: {nfiles}; hit files: {len(results)}")
    for p, hits in sorted(results, key=lambda x: -sum(v[0] for v in x[1].values())):
        rel = os.path.relpath(p, ROOT)
        size = os.path.getsize(p)
        desc = ", ".join(f"{k}×{v[0]}@{v[1]}" for k, v in sorted(hits.items()))
        print(f"{rel}\t{size}\t{desc}")


if __name__ == "__main__":
    main()
