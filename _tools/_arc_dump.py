# -*- coding: utf-8 -*-
"""索引器-2c：对象清单 + 名称提取 + 桥名定位（含 0x155f00 之后的非标准记录区）。

只读。用法: python _arc_dump.py <xxx.bdn>
"""
import io
import re
import struct
import sys
import zipfile
import collections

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


def is_level1(seg):
    """GBK 一级汉字（常用字）判定：首字节 0xB0-0xD7；ASCII 允许。"""
    i = 0
    cjk = 0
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
        if not (0xB0 <= b <= 0xD7 and 0xA1 <= b2 <= 0xFE):
            return False
        cjk += 1
        i += 2
    return cjk > 0


def clean_strings(buf, start, end, limit=400):
    """在 [start,end) 内扫描 1 字节长度前缀串，返回 [(off, text)]。"""
    out = []
    p = start
    while p < end and len(out) < limit:
        seg, nxt = read_str(buf, p)
        if seg is None or len(seg) < 2 or len(seg) > 120:
            p += 1
            continue
        if is_level1(seg):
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
            out.append(dict(off=i, seq=seq, oid=oid, zeros=z, body=p,
                            pre2=raw[i - 2:i].hex() if i >= 2 else ""))
        i += 4
    return out


def class_tags(raw):
    tags = []
    i = 0
    while True:
        i = raw.find(b"\xff\xff", i)
        if i < 0 or i + 6 > len(raw):
            break
        schema, ln = struct.unpack_from("<HH", raw, i + 2)
        if 0 < ln <= 64 and i + 6 + ln <= len(raw):
            nm = raw[i + 6:i + 6 + ln]
            if NAME_RE.match(nm):
                tags.append((i, nm.decode("ascii"), i + 6 + ln))
        i += 2
    return tags


def main():
    raw = load_p1(sys.argv[1])
    heads = find_headers(raw)
    tags = class_tags(raw)
    print("对象头 %d 个；类标记 %d 个" % (len(heads), len(tags)))

    # 头 → 类：头之前紧邻类标记
    tagend = {end: (off, nm) for off, nm, end in tags}
    for h in heads:
        h["cls"] = tagend[h["off"]][1] if h["off"] in tagend else None

    # 按 pre2 分组，用组内首个（有类标记的）对象定类
    grp = collections.defaultdict(list)
    for h in heads:
        grp[h["pre2"]].append(h)
    for pre2, hs in grp.items():
        known = None
        for h in hs:
            if h["cls"]:
                known = h["cls"]
                break
        if known:
            for h in hs:
                if not h["cls"]:
                    h["cls"] = known + "(推断)"
                    h["cls_src"] = "pre2=%s" % pre2

    print("=== 对象表（含体首字符串） ===")
    for h in heads:
        body_end = min(len(raw), h["body"] + 6000)
        ss = clean_strings(raw, h["body"], body_end, limit=14)
        print("0x%08x seq=%-4d oid=%-7d zeros=%-3d pre2=%-5s cls=%-26s" % (
            h["off"], h["seq"], h["oid"], h["zeros"], h["pre2"], h["cls"] or "?"))
        print("     strs: %s" % " | ".join("%s@+%d" % (t, o - h["body"]) for o, t in ss[:10]))

    # ---- 桥名候选定位 ----
    print("=== 桥名候选定位 ===")
    for nm in ("金银岛中桥", "柬埔寨湄公河大桥", "芒岗1号大桥"):
        pat = nm.encode("gbk")
        offs = []
        i = raw.find(pat)
        while i >= 0:
            offs.append(i)
            i = raw.find(pat, i + 1)
        print("  %-10s 出现 %d 次" % (nm, len(offs)))
        for o in offs[:6]:
            # 最近的类标记与对象头
            pt = None
            for toff, tnm, tend in tags:
                if tend <= o:
                    pt = (toff, tnm)
                else:
                    break
            ph = None
            for h in heads:
                if h["off"] <= o:
                    ph = h
                else:
                    break
            ctxs = clean_strings(raw, max(0, o - 200), min(len(raw), o + 200), limit=10)
            print("     @0x%08x 最近类标记=%s 最近对象头=%s" % (
                o, pt[1] if pt else "-",
                ("0x%08x/%s" % (ph["off"], ph["cls"] or "?")) if ph else "-"))
            print("        附近串: %s" % " | ".join(t for _o, t in ctxs))

    # ---- 非标准记录区（0x155f00 之后）类标记后的内容 ----
    print("=== 尾部记录区类标记后的字符串 ===")
    for toff, tnm, tend in tags:
        if toff < 0x150000:
            continue
        ss = clean_strings(raw, tend, min(len(raw), tend + 800), limit=18)
        print("  %-26s @0x%08x -> %s" % (tnm, toff, " | ".join(t for _o, t in ss[:14])))


if __name__ == "__main__":
    main()
