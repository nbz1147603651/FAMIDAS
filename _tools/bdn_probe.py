# -*- coding: utf-8 -*-
"""探查 BDN（方案设计师工程包）内部结构。

BDN = ZIP 外壳，内含 4 个 OLE 复合文档（.bdn/.sjf/.tsn/.exp）+ 1 个自定义二进制（.acc）。
本脚本只读，不修改源文件；产物写到 output/bdn/。
"""
import os
import re
import sys
import json
import struct

import olefile

OUT = r"D:\VScode_mac\FAMIDAS\output\bdn"
REPORT = os.path.join(OUT, "bdn_streams.json")


def probe(path):
    info = {"file": os.path.basename(path), "size": os.path.getsize(path), "streams": []}
    if not olefile.isOleFile(path):
        info["ole"] = False
        return info
    info["ole"] = True
    with olefile.OleFileIO(path) as ole:
        for entry in ole.listdir(streams=True, storages=True):
            try:
                size = ole.get_size(entry)
            except Exception:
                size = None
            rec = {"path": "/".join(entry), "size": size}
            if ole.exists(entry) and ole.get_type(entry) == olefile.STGTY_STREAM:
                try:
                    head = ole.openstream(entry).read(64)
                    rec["head_hex"] = head[:16].hex()
                    rec["head_ascii"] = "".join(
                        chr(b) if 32 <= b < 127 else "." for b in head[:48]
                    )
                except Exception as exc:  # noqa: BLE001
                    rec["error"] = str(exc)
            info["streams"].append(rec)
    info["streams"].sort(key=lambda r: (r["path"].count("/"), r["path"]))
    return info


def main():
    files = sorted(
        os.path.join(OUT, f) for f in os.listdir(OUT) if f.lower().endswith((".bdn", ".sjf", ".tsn", ".exp"))
    )
    result = [probe(p) for p in files]
    with open(REPORT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    for info in result:
        print("=" * 78)
        print(f"{info['file']}  {info['size']} bytes  ole={info.get('ole')}")
        for rec in info["streams"]:
            depth = rec["path"].count("/")
            print(
                "  " * depth
                + f"- {rec['path'].split('/')[-1]:<40} {str(rec.get('size')):>10}  {rec.get('head_ascii','')[:44]}"
            )
        print(f"  streams={len(info['streams'])}")
    print("report ->", REPORT)


if __name__ == "__main__":
    main()
