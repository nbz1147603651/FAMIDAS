# -*- coding: utf-8 -*-
"""在安装目录里找"可读的 V4 生成逻辑"：GBK 的 静力计算模型 / 水平力分配模型 / 抗震模型，
以及 ASCII 的 UpdateDBModel / DB4Model / writeJsonAs。只读。"""
import os, sys
root = sys.argv[1]
marks = {
    "静力计算模型".encode("gbk"): "静力计算模型",
    "水平力分配模型".encode("gbk"): "水平力分配模型",
    "抗震模型".encode("gbk"): "抗震模型",
    b"UpdateDBModel": "UpdateDBModel",
    b"DB4Model": "DB4Model",
    b"DB4Project": "DB4Project",
    b"writeJsonAs": "writeJsonAs",
}
exts = (".lua", ".txt", ".cfg", ".ini", ".xml", ".json", ".csv", ".js", ".py", ".dat", ".tpl", ".mdb")
hits = {}
nfiles = 0; nbytes = 0; skipped = 0
for dp, dn, fn in os.walk(root):
    for f in fn:
        p = os.path.join(dp, f)
        try:
            sz = os.path.getsize(p)
        except OSError:
            continue
        if sz > 60 * 1024 * 1024:
            skipped += 1
            continue
        nfiles += 1
        try:
            with open(p, "rb") as fh:
                data = fh.read()
        except OSError:
            continue
        nbytes += len(data)
        for b, name in marks.items():
            c = data.count(b)
            if c:
                hits.setdefault(p, {})[name] = c
print("扫描文件 %d 个 / %.1f MB，跳过超大文件 %d 个" % (nfiles, nbytes / 1048576.0, skipped))
for p in sorted(hits):
    print("  %-70s %s" % (p[len(root):][:70], hits[p]))
