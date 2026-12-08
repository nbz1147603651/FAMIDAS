# -*- coding: utf-8 -*-
"""索引器-1：CArchive 标记/引用格式与"名称字段"位置摸底。

只读。用法: python _arc_explore.py <xxx.bdn>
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


def read_count(buf, off):
    """MFC WriteCount/ReadCount: WORD；若为 0xFFFF 则后跟 DWORD。返回 (值, 新偏移)。"""
    if off + 2 > len(buf):
        return None, off
    (w,) = struct.unpack_from("<H", buf, off)
    if w == 0xFFFF:
        if off + 6 > len(buf):
            return None, off
        (d,) = struct.unpack_from("<I", buf, off + 2)
        return d, off + 6
    return w, off + 2


def try_strings(buf, off, limit=6):
    """从 off 起尝试按"长度前缀字符串"连续解析，返回 [(len, text, off)]。"""
    out = []
    cur = off
    for _ in range(limit):
        n, nxt = read_count(buf, cur)
        if n is None or n == 0 or n > 512 or nxt + n > len(buf):
            break
        seg = buf[nxt:nxt + n]
        try:
            txt = seg.decode("gbk")
        except UnicodeDecodeError:
            try:
                txt = seg.decode("ascii")
            except UnicodeDecodeError:
                break
        if not txt.strip():
            break
        out.append((n, txt, cur))
        cur = nxt + n
    return out


def main():
    raw = load_p1(sys.argv[1])
    n = len(raw)
    print("P1Manager %d 字节" % n)

    # ---- 1) 宽松类标记扫描：FF FF + schema(u16) + count(u16) + 名称 ----
    tags = []
    i = 0
    while True:
        i = raw.find(b"\xff\xff", i)
        if i < 0 or i + 6 > n:
            break
        schema, ln = struct.unpack_from("<HH", raw, i + 2)
        if 0 < ln <= 64 and i + 6 + ln <= n:
            name = raw[i + 6:i + 6 + ln]
            if NAME_RE.match(name):
                tags.append((i, schema, name.decode("ascii")))
        i += 2
    print("=== 宽松类标记 %d 个 ===" % len(tags))
    order = {}
    for k, (off, schema, name) in enumerate(tags):
        order[name] = k
        print("  #%-2d @0x%08x schema=%-3d %s" % (k, off, schema, name))

    # ---- 2) 0x7FFF 之后的 u16 分布（验证"类引用"语义） ----
    print("=== 0x7FFF 出现处及其后 u16 ===")
    hist = collections.Counter()
    refs = []
    j = 0
    while True:
        j = raw.find(b"\xff\x7f", j)  # 小端 0x7FFF
        if j < 0 or j + 4 > n:
            break
        (idx,) = struct.unpack_from("<H", raw, j + 2)
        hist[idx] += 1
        refs.append((j, idx))
        j += 2
    print("  出现 %d 处；后随 u16 直方图: %s" % (len(refs), dict(sorted(hist.items()))))
    print("  最大索引 %d，类标记数 %d" % (max(hist) if hist else -1, len(tags)))
    for off, idx in refs[:40]:
        nm = tags[idx][2] if 0 <= idx < len(tags) else "??"
        print("    @0x%08x idx=%-3d -> %s" % (off, idx, nm))

    # ---- 3) 0x8000|idx 形态（对象引用）计数 ----
    cnt = collections.Counter()
    for off in range(0, n - 1, 2):
        w = raw[off] | (raw[off + 1] << 8)
        if 0x8000 <= w <= 0x8000 + 64:
            cnt[w - 0x8000] += 1
    print("=== 0x8000|idx（idx<=64）出现次数 ===")
    print("  " + ", ".join("%d:%d" % (k, v) for k, v in sorted(cnt.items())))

    # ---- 4) 每个对象标记后紧跟的字节与长度前缀字符串 ----
    print("=== 对象标记后的前 64 字节 + 长度前缀字符串尝试 ===")
    marks = [(off, "TAG", name) for off, _s, name in tags]
    marks += [(off, "REF", tags[idx][2] if 0 <= idx < len(tags) else "idx%d" % idx)
              for off, idx in refs]
    marks.sort()
    for off, kind, name in marks:
        hdr = 6 + (len(name) if kind == "TAG" else 4)
        body = off + hdr
        hexs = raw[body:body + 32].hex()
        ss = try_strings(raw, body, limit=5)
        print("  @0x%08x %s %-24s hex=%s" % (off, kind, name, hexs))
        print("        strs=%s" % [(t, hex(o)) for _l, t, o in ss])


if __name__ == "__main__":
    main()
