# -*- coding: utf-8 -*-
"""索引器-1b：用对象 ID 与名称串定位对象边界、名称编码与"类引用"编码。

只读。用法: python _arc_ids.py <xxx.bdn>
"""
import io
import re
import struct
import sys
import zipfile

import olefile


def load_p1(src):
    z = zipfile.ZipFile(src)
    inner = [n for n in z.namelist() if n.lower().endswith(".bdn")][0]
    ole = olefile.OleFileIO(io.BytesIO(z.read(inner)))
    return ole.openstream(["P1Manager"]).read()


def find_all(buf, pat):
    out = []
    i = buf.find(pat)
    while i >= 0:
        out.append(i)
        i = buf.find(pat, i + 1)
    return out


def ctx(buf, off, before=16, after=48):
    s = max(0, off - before)
    e = min(len(buf), off + after)
    return buf[s:e].hex()


def main():
    raw = load_p1(sys.argv[1])
    print("P1Manager %d 字节" % len(raw))

    # ---- 1) 对象 ID（DWORD）出现位置 ----
    ids = [20768, 20769, 20774, 20777, 20780, 20781, 20782, 20783, 18469, 20203]
    print("=== 对象 ID 出现位置 ===")
    for v in ids:
        pat = struct.pack("<I", v)
        hits = find_all(raw, pat)
        print("  id %-6d (0x%04x) 出现 %d 次" % (v, v, len(hits)))
        for h in hits[:6]:
            print("     @0x%08x  ctx(-16,+40)=%s" % (h, ctx(raw, h, 16, 40)))

    # ---- 2) 对象头形态 18 00 00 00 ----
    hdr = find_all(raw, b"\x18\x00\x00\x00")
    print("=== 头形态 0x18 出现 %d 次 ===" % len(hdr))
    for h in hdr[:30]:
        print("   @0x%08x  +32=%s" % (h, raw[h:h + 32].hex()))

    # ---- 3) 名称串的编码（看前置字节） ----
    names = ["等高通用箱梁1", "等高通用箱梁2", "桩柱式桥台2", "桩柱式桥台4",
             "薄壁桥台1", "薄壁桥台3", "左幅", "右幅", "金银岛中桥", "柬埔寨湄公河大桥"]
    print("=== 名称串编码 ===")
    for nm in names:
        pat = nm.encode("gbk")
        hits = find_all(raw, pat)
        print("  %-12s 出现 %d 次" % (nm, len(hits)))
        for h in hits[:3]:
            pre = raw[max(0, h - 12):h].hex()
            post = raw[h + len(pat):h + len(pat) + 16].hex()
            print("     @0x%08x pre(-12)=%s post(+16)=%s" % (h, pre, post))

    # ---- 4) 在"左幅_0"附近看结构 ----
    for nm in ("左幅_0", "左幅_1", "右幅_0", "右幅_1"):
        pat = nm.encode("gbk")
        hits = find_all(raw, pat)
        print("  %-8s 出现 %d 次 %s" % (nm, len(hits), ["0x%08x" % h for h in hits[:6]]))
        for h in hits[:2]:
            print("     pre(-16)=%s" % raw[max(0, h - 16):h].hex())


if __name__ == "__main__":
    main()
