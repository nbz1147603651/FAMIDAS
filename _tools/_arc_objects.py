# -*- coding: utf-8 -*-
"""索引器-2a：扫描 P1Manager 中的对象头，建立 对象ID/序号/类/名称 候选表。

对象头（实测形态，29 字节）：
    18 00 00 00 | 序号 DWORD | 对象ID DWORD | 00 | 01 00 00 00 | 12 个 0x00
紧随其后是对象体；对象体里的字符串是 "1 字节长度 + GBK"（0xFF 时后跟 WORD 长度）。

类判定：
  1) 头之前紧邻 0xFFFF + schema + 长度 + 类名（类标记）→ 类名已知（该类首个实例）
  2) 否则看头前 2 字节标签（疑似 0x7FFF+idx 类引用 或 0x8000|idx 对象引用）
     → 用"体指纹"与已知首实例匹配来推断类

只读。用法: python _arc_objects.py <xxx.bdn>
"""
import io
import re
import struct
import sys
import zipfile
import collections

import olefile

NAME_RE = re.compile(rb"^[A-Za-z_][A-Za-z0-9_]{2,63}$")
GBK_OK = re.compile(r"^(?:[\u4e00-\u9fff\u3000-\u303f\uff00-\uffefA-Za-z0-9_\-\.\(\)（）【】、，。：；%/\\@\+\*\#\[\]\{\} ])+$")


def load_p1(src):
    z = zipfile.ZipFile(src)
    inner = [n for n in z.namelist() if n.lower().endswith(".bdn")][0]
    ole = olefile.OleFileIO(io.BytesIO(z.read(inner)))
    return ole.openstream(["P1Manager"]).read()


def read_str(buf, off):
    """1 字节长度前缀字符串；0xFF 时后跟 WORD。返回 (text, next_off) 或 (None, off)。"""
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
    seg = buf[s:s + n]
    try:
        txt = seg.decode("gbk")
    except UnicodeDecodeError:
        return None, off
    return txt, s + n


def find_headers(raw):
    """严格匹配对象头签名。"""
    out = []
    for off in range(0, len(raw) - 29):
        if raw[off:off + 4] != b"\x18\x00\x00\x00":
            continue
        if raw[off + 12] != 0x00:
            continue
        if raw[off + 13:off + 17] != b"\x01\x00\x00\x00":
            continue
        if raw[off + 17:off + 29] != b"\x00" * 12:
            continue
        seq, oid = struct.unpack_from("<II", raw, off + 4)
        if seq > 100000 or oid > 0x7FFFFFFF:
            continue
        out.append((off, seq, oid))
    return out


def class_tag_before(raw, off):
    """若 off 之前紧邻一个类标记，返回类名。"""
    for back in range(8, 90):
        p = off - back
        if p < 0:
            break
        if raw[p:p + 2] != b"\xff\xff":
            continue
        schema, ln = struct.unpack_from("<HH", raw, p + 2)
        if 0 < ln <= 64 and p + 6 + ln == off:
            name = raw[p + 6:p + 6 + ln]
            if NAME_RE.match(name):
                return name.decode("ascii"), p
    return None, None


def main():
    raw = load_p1(sys.argv[1])
    heads = find_headers(raw)
    print("P1Manager %d 字节；严格对象头 %d 个" % (len(raw), len(heads)))

    # 类标记全集（顺序 = 首次写入顺序）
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
                tags.append((i, nm.decode("ascii")))
        i += 2
    print("类标记 %d 个" % len(tags))

    rows = []
    for off, seq, oid in heads:
        cls, tagpos = class_tag_before(raw, off)
        pre2 = raw[off - 2:off].hex() if off >= 2 else ""
        body = off + 29
        fp = raw[body:body + 48].hex()
        # 名称候选：体前 4KB 内的中文串
        names = []
        p = body
        end = min(len(raw), body + 4096)
        while p < end:
            txt, nxt = read_str(raw, p)
            if txt is None:
                p += 1
                continue
            if txt and GBK_OK.match(txt) and len(txt) >= 2 and re.search(r"[\u4e00-\u9fff]", txt):
                names.append(txt)
            p = nxt
        rows.append(dict(off=off, seq=seq, oid=oid, cls=cls, pre2=pre2, fp=fp, names=names[:8]))

    # 体指纹 → 已知类（用首个实例的类名）
    fp2cls = {}
    for r in rows:
        if r["cls"]:
            fp2cls.setdefault(r["fp"][:32], r["cls"])
    print("=== 对象表 ===")
    print("%-10s %-6s %-8s %-24s %-6s %s" % ("offset", "序号", "对象ID", "类", "前2字节", "名称候选"))
    unresolved = collections.Counter()
    for r in rows:
        cls = r["cls"] or fp2cls.get(r["fp"][:32])
        if cls is None:
            unresolved[r["pre2"]] += 1
        print("0x%08x %-6d %-8d %-24s %-6s %s" % (
            r["off"], r["seq"], r["oid"], cls or "?", r["pre2"],
            " | ".join(r["names"][:4])))
    print("=== 未解析（按前 2 字节标签统计） ===")
    for k, v in unresolved.most_common():
        print("  %s : %d" % (k, v))


if __name__ == "__main__":
    main()
