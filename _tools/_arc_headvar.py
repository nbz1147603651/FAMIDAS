# -*- coding: utf-8 -*-
"""索引器-2b：对象头变体诊断。列出所有 18 00 00 00 出现处，逐条判定签名条件。

只读。用法: python _arc_headvar.py <xxx.bdn>
"""
import io
import struct
import sys
import zipfile

import olefile


def load_p1(src):
    z = zipfile.ZipFile(src)
    inner = [n for n in z.namelist() if n.lower().endswith(".bdn")][0]
    ole = olefile.OleFileIO(io.BytesIO(z.read(inner)))
    return ole.openstream(["P1Manager"]).read()


def main():
    raw = load_p1(sys.argv[1])
    n = len(raw)
    hits = []
    i = 0
    while True:
        i = raw.find(b"\x18\x00\x00\x00", i)
        if i < 0:
            break
        hits.append(i)
        i += 4
    print("0x18 出现 %d 处" % len(hits))

    strict = 0
    print("%-10s %-6s %-8s %-4s %-6s %-6s %s" % ("offset", "seq", "oid", "b12", "b13-16", "zeros", "后 16 字节"))
    for off in hits:
        if off + 40 > n:
            continue
        seq, oid = struct.unpack_from("<II", raw, off + 4)
        b12 = raw[off + 12]
        b1316 = raw[off + 13:off + 17].hex()
        zrun = 0
        p = off + 17
        while p < n and raw[p] == 0 and zrun < 64:
            zrun += 1
            p += 1
        ok = (b12 == 0 and b1316 == "01000000" and zrun >= 12 and seq <= 100000 and 0 < oid <= 0x7FFFFFFF)
        if ok:
            strict += 1
        if zrun >= 4 and seq <= 100000 and 0 < oid <= 0x7FFFFFFF:
            print("0x%08x %-6d %-8d %-4s %-6s %-6d %s %s" % (
                off, seq, oid, "%02x" % b12, b1316, zrun,
                raw[p:p + 16].hex(), "STRICT" if ok else ""))
    print("严格命中 %d" % strict)


if __name__ == "__main__":
    main()
