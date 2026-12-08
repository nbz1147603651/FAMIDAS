# -*- coding: utf-8 -*-
"""扫描方案设计师安装目录：谁导入了关键模块（原始字节查 DLL 名/符号名）。

只读。用法: python imp_scan.py
"""
import os

ROOT = r"D:\Program Files\Tonghao\方案设计师V2026企业版"
TARGETS = {
    "WraperP1manager.dll": b"WraperP1manager",
    "LoadBDNFile": b"LoadBDNFile",
    "DBModelScript.dll": b"DBModelScript",
    "GWP1Manager.dll": b"GWP1Manager",
    "PythonDataLib.dll": b"PythonDataLib",
    "python3": b"python3",
    "lua53": b"lua53",
    "Py_Initialize": b"Py_Initialize",
    "luaL_newstate": b"luaL_newstate",
}
PE = {".dll", ".exe", ".pyd"}


def main():
    rows = []
    py_files = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d.lower() not in {"osgplugins-3.6.4", "osgplugins-3.6.5", "gdal-data", "fonts", "texture", "image", "icons", "start_page"}]
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            p = os.path.join(dirpath, fn)
            if ext == ".py":
                py_files.append((os.path.relpath(p, ROOT), os.path.getsize(p)))
            if ext not in PE:
                continue
            try:
                with open(p, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            hits = {k: data.count(v) for k, v in TARGETS.items() if data.count(v)}
            if hits:
                rows.append((os.path.relpath(p, ROOT), len(data), hits))
    print("== 命中模块 ==")
    for rel, size, hits in sorted(rows):
        print(f"{rel}\t{size}\t" + ", ".join(f"{k}×{v}" for k, v in hits.items()))
    print("\n== .py 文件 ==")
    for rel, size in sorted(py_files):
        print(f"{rel}\t{size}")


if __name__ == "__main__":
    main()
