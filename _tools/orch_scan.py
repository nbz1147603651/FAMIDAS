# -*- coding: utf-8 -*-
"""定位 V4 导出编排者：扫描各 PE 中是否出现关键符号名（导入表/字符串）。

只读。用法: python orch_scan.py
"""
import os

ROOT = r"D:\Program Files\Tonghao\方案设计师V2026企业版"
SYMS = {
    "writeJsonAs(DB4Project)": b"?writeJsonAs@DB4Project@ModelScript@@",
    "writeJson(DB4Project)": b"?writeJson@DB4Project@ModelScript@@",
    "readJson(DB4Project)": b"?readJson@DB4Project@ModelScript@@",
    "addModel(DB4Project)": b"?addModel@DB4Project@ModelScript@@",
    "addModelRelation": b"?addModelRelation@DB4Project@ModelScript@@",
    "addTLModel": b"?addTLModel@DB4Project@ModelScript@@",
    "UpdateDBModel(CP2Obj)": b"?UpdateDBModel@CP2Obj@@",
    "LoadToJson": b"LoadToJson@",
    "IsIcludeBridge": b"IsIcludeBridge@",
    "CalcExportMatUI": b"CalcExportMatUI@",
    "LoadFile(CP1Manager)": b"?LoadFile@CP1Manager@@",
    "LoadBDNFile": b"LoadBDNFile@@",
    "GetAllBridgeName": b"GetAllBridgeName@@",
    "GetAllBridgeFuNames": b"GetAllBridgeFuNames",
    "GetBridgeFuByQiao": b"GetBridgeFuByQiao@CP1Manager@@",
    "CreateP2": b"CreateP2@@",
    "DB4Project_ctor": b"??0DB4Project@ModelScript@@",
}
PE = {".dll", ".exe", ".pyd"}


def main():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d.lower() not in {"osgplugins-3.6.4", "osgplugins-3.6.5", "gdal-data", "fonts", "texture", "image", "icons", "start_page", "example", "temp", "project"}]
        for fn in sorted(filenames):
            ext = os.path.splitext(fn)[1].lower()
            if ext not in PE:
                continue
            p = os.path.join(dirpath, fn)
            try:
                with open(p, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            hits = {k: data.count(v) for k, v in SYMS.items() if data.count(v)}
            if hits:
                print(f"{os.path.relpath(p, ROOT)}\t{len(data)}\t" + ", ".join(f"{k}×{v}" for k, v in hits.items()))


if __name__ == "__main__":
    main()
