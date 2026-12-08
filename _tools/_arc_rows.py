# -*- coding: utf-8 -*-
"""索引器-3b：多桥工程的"桥梁表行"结构探查。

找出所有含 '#' 的长度前缀串（候选桥幅映射串 / 构件配置串），打印其前后串，
用于确定"桥名 / 桥幅 / 构件配置"在行内的位置规律。

只读。用法: python _arc_rows.py <xxx.bdn> [最多打印行数]
"""
import io
import re
import struct
import sys
import zipfile

import olefile

LOOSE = re.compile(r"^[^;#\s]+#[^;#\s]+(?:;[^;#\s]+#[^;#\s]+)*$")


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
        return b"", s
    if s + n > len(buf):
        return None, off
    return buf[s:s + n], s + n


def printable(seg):
    i = 0
    while i < len(seg):
        b = seg[i]
        if b < 0x80:
            if b < 0x20 or b == 0x7F:
                return False
            i += 1
            continue
        if i + 1 >= len(seg) or not (0xA1 <= seg[i + 1] <= 0xFE):
            return False
        i += 2
    return True


def strings_near(buf, start, end, limit=60):
    out = []
    p = max(0, start)
    while p < end and len(out) < limit:
        seg, nxt = read_str(buf, p)
        if seg is None or not seg or len(seg) > 300:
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


def main():
    raw = load_p1(sys.argv[1])
    maxrows = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    print("P1Manager %d 字节" % len(raw))

    # 所有含 '#' 的候选串
    cands = []
    seen = set()
    q = 0
    while True:
        q = raw.find(b"#", q)
        if q < 0:
            break
        for p in range(max(0, q - 255), q + 1):
            if p in seen:
                continue
            L = raw[p]
            if L == 0xFF:
                continue
            if 1 <= L <= 254 and p + 1 + L > q and p + 1 <= q:
                seg, _n = read_str(raw, p)
                if seg is None or b"#" not in seg or not printable(seg):
                    continue
                txt = seg.decode("gbk", "ignore")
                if LOOSE.match(txt):
                    seen.add(p)
                    cands.append((p, txt))
        q += 1
    cands.sort()
    print("含 '#' 的候选串 %d 个" % len(cands))
    for k, (off, txt) in enumerate(cands[:maxrows]):
        print("=== #%d @0x%08x  %s" % (k, off, txt[:200]))
        before = strings_near(raw, off - 1200, off, limit=30)
        after = strings_near(raw, off, off + 600, limit=14)
        print("   前: %s" % " | ".join(t for _o, t in before[-16:]))
        print("   后: %s" % " | ".join(t for _o, t in after[:12]))


if __name__ == "__main__":
    main()
