# -*- coding: utf-8 -*-
"""索引器-3a：桥名（桥梁表行）与 构件↔桥幅 显式引用探测。

只读。用法: python _arc_link.py <xxx.bdn>
"""
import io
import re
import struct
import sys
import zipfile

import olefile

NAME_RE = re.compile(rb"^[A-Za-z_][A-Za-z0-9_]{2,63}$")


def load_p1(src):
    z = zipfile.ZipFile(src)
    inner = [n for n in z.namelist() if n.lower().endswith(".bdn")][0]
    ole = olefile.OleFileIO(io.BytesIO(z.read(inner)))
    return ole.openstream(["P1Manager"]).read()


def read_str(buf, off):
    if off >= len(buf):
        return None, off
    b = buf[off]
    if b == 0xFF:
        if off + 3 > len(buf):
            return None, off
        (n,) = struct.unpack_from("<H", buf, off + 1)
        s = off + 3
    else:
        n = b
        s = off + 1
    if n == 0:
        return "", s
    if s + n > len(buf):
        return None, off
    return buf[s:s + n], s + n


def printable(seg):
    """允许 ASCII 与 GBK 任意双字节（不做一级字过滤，避免漏掉数字/符号）。"""
    i = 0
    while i < len(seg):
        b = seg[i]
        if b < 0x80:
            if b < 0x20 or b == 0x7F:
                return False
            i += 1
            continue
        if i + 1 >= len(seg):
            return False
        b2 = seg[i + 1]
        if not (0xA1 <= b2 <= 0xFE):
            return False
        i += 2
    return True


def strings_in(buf, start, end, limit=400):
    out = []
    p = start
    while p < end and len(out) < limit:
        seg, nxt = read_str(buf, p)
        if seg is None or len(seg) < 1 or len(seg) > 200:
            p += 1
            continue
        if printable(seg):
            try:
                txt = seg.decode("gbk")
            except UnicodeDecodeError:
                p += 1
                continue
            out.append((p, txt))
            p = nxt
        else:
            p += 1
    return out


def find_headers(raw):
    out = []
    i = 0
    while True:
        i = raw.find(b"\x18\x00\x00\x00", i)
        if i < 0 or i + 40 > len(raw):
            break
        seq, oid = struct.unpack_from("<II", raw, i + 4)
        if raw[i + 12] == 0 and raw[i + 13:i + 17] == b"\x01\x00\x00\x00" \
                and raw[i + 17:i + 25] == b"\x00" * 8 and seq <= 100000 and 0 < oid <= 0x7FFFFFFF:
            z = 0
            p = i + 17
            while p < len(raw) and raw[p] == 0 and z < 64:
                z += 1
                p += 1
            out.append(dict(off=i, seq=seq, oid=oid, zeros=z, body=p))
        i += 4
    return out


def main():
    raw = load_p1(sys.argv[1])
    heads = find_headers(raw)
    heads.sort(key=lambda h: h["off"])
    for k, h in enumerate(heads):
        h["end"] = heads[k + 1]["off"] if k + 1 < len(heads) else len(raw)

    # ---- 1) 关键记录区全量字符串 ----
    regions = [
        ("CSchemeInfo", 0x00156a96, 0x00156bca),
        ("CBridgeTableItem", 0x00156bca, 0x00156e1e),
        ("CZFLTableItem", 0x00156e1e, 0x00156e99),
        ("CJCBGBTableItem", 0x00156e99, 0x00156fc5),
        ("CObserverItem", 0x00156fc5, 0x0015702a),
        ("CBridgeTagItem", 0x0015702a, 0x0015715f),
        ("CSubCalcTableItem", 0x0015715f, 0x00157304),
        ("CNormalStatisSet", 0x00157304, 0x001573c5),
        ("CQiaoDefineData", 0x00186970, 0x001874a0),
    ]
    for nm, s, e in regions:
        ss = strings_in(raw, s, e, limit=200)
        print("=== %s [0x%08x,0x%08x) 共 %d 串 ===" % (nm, s, e, len(ss)))
        print("   " + " | ".join(t for _o, t in ss))

    # ---- 2) "43.5m桥" 与桥名候选 ----
    print("=== 桥名候选串出现次数 ===")
    for nm in ("43.5m桥", "43.5m桥左幅", "43.5m桥右幅", "金银岛中桥", "柬埔寨湄公河大桥",
               "芒岗1号大桥", "左右幅", "默认桥梁"):
        pat = nm.encode("gbk")
        c = raw.count(pat)
        print("  %-14s %d" % (nm, c))

    # ---- 3) 构件/桥幅 对象体内的显式 ID 引用 ----
    comp_ids = [20774, 20775, 20776, 20777, 20778, 20779]
    fu_ids = [20768, 20771]
    print("=== 对象体内 ID 引用 ===")
    for h in heads:
        if h["oid"] not in comp_ids + fu_ids:
            continue
        body = raw[h["body"]:h["end"]]
        hits = []
        for target in comp_ids + fu_ids:
            if target == h["oid"]:
                continue
            pat = struct.pack("<I", target)
            n = body.count(pat)
            if n:
                hits.append("%d×%d" % (target, n))
        # 独立"左幅/右幅"串（长度前缀 4 字节）
        side = []
        for nm, pat in (("左幅", b"\x04\xd7\xf3\xb7\xf9"), ("右幅", b"\x04\xd3\xd2\xb7\xf9")):
            n = body.count(pat)
            if n:
                side.append("%s×%d" % (nm, n))
        print("  oid=%-7d off=0x%08x 区间=%d 字节  ID引用=[%s]  独立桥幅串=[%s]" % (
            h["oid"], h["off"], h["end"] - h["body"], ", ".join(hits), ", ".join(side)))

    # ---- 4) 构件对象体内的桥幅名附近串 ----
    print("=== 构件对象体内 '左幅'/'右幅' 附近串 ===")
    for h in heads:
        if h["oid"] not in comp_ids:
            continue
        for nm in ("左幅", "右幅"):
            pat = nm.encode("gbk")
            i = raw.find(pat, h["body"], h["end"])
            cnt = 0
            while i >= 0 and cnt < 2:
                ss = strings_in(raw, max(h["body"], i - 80), min(h["end"], i + 120), limit=8)
                print("  oid=%-7d %s @0x%08x 附近: %s" % (h["oid"], nm, i, " | ".join(t for _o, t in ss)))
                i = raw.find(pat, i + 1, h["end"])
                cnt += 1


if __name__ == "__main__":
    main()
