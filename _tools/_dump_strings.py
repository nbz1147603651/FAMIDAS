# -*- coding: utf-8 -*-
"""把二进制里的文本串全量导出（UTF-16LE 与 GBK 各一份），便于检索 UI 标签。

只读。用法: python _dump_strings.py <文件> <输出前缀> [最小长度]
"""
import sys


def runs_utf16(data, minlen=2):
    out = []
    buf = []
    start = None
    i = 0
    n = len(data) - (len(data) % 2)
    while i < n:
        u = data[i] | (data[i + 1] << 8)
        ok = ((0x20 <= u <= 0x7E) or (0x4E00 <= u <= 0x9FFF) or (0x3000 <= u <= 0x303F)
              or (0xFF00 <= u <= 0xFFEF) or u in (0x2018, 0x2019, 0x201C, 0x201D, 0x2026))
        if ok:
            if start is None:
                start = i
            buf.append(u)
            i += 2
            continue
        if len(buf) >= minlen:
            out.append((start, "".join(chr(c) for c in buf)))
        buf = []
        start = None
        i += 2
    if len(buf) >= minlen:
        out.append((start, "".join(chr(c) for c in buf)))
    return out


def runs_gbk(data, minlen=2):
    out = []
    buf = bytearray()
    start = None
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if 0x20 <= b <= 0x7E:
            if start is None:
                start = i
            buf.append(b)
            i += 1
            continue
        if 0x81 <= b <= 0xFE and i + 1 < n and 0x40 <= data[i + 1] <= 0xFE:
            if start is None:
                start = i
            buf.append(b)
            buf.append(data[i + 1])
            i += 2
            continue
        if len(buf) >= minlen:
            try:
                out.append((start, buf.decode("gbk")))
            except Exception:  # noqa: BLE001
                pass
        buf = bytearray()
        start = None
        i += 1
    if len(buf) >= minlen:
        try:
            out.append((start, buf.decode("gbk")))
        except Exception:  # noqa: BLE001
            pass
    return out


def main():
    path = sys.argv[1]
    prefix = sys.argv[2]
    minlen = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    with open(path, "rb") as fh:
        data = fh.read()
    for tag, fn in (("utf16", runs_utf16), ("gbk", runs_gbk)):
        rs = fn(data, minlen)
        outp = "%s_%s.txt" % (prefix, tag)
        with open(outp, "w", encoding="utf-8") as fh:
            for off, s in rs:
                fh.write("0x%08X\t%s\n" % (off, s))
        print("%s: %d 条 -> %s" % (tag, len(rs), outp))


if __name__ == "__main__":
    main()
