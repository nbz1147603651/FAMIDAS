# -*- coding: utf-8 -*-
"""抽取指定关键字在二进制里的"邻近文本块"，用于判断它属于哪个菜单/对话框。

只读。用法:
  python _string_neighborhood.py <文件> <关键字> [窗口字节数]
"""
import sys


def runs_gbk(data):
    out = []
    buf = bytearray()
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if 0x20 <= b <= 0x7E:
            buf.append(b)
            i += 1
            continue
        if 0x81 <= b <= 0xFE and i + 1 < n and 0x40 <= data[i + 1] <= 0xFE:
            buf.append(b)
            buf.append(data[i + 1])
            i += 2
            continue
        if len(buf) >= 2:
            try:
                out.append(buf.decode("gbk"))
            except Exception:  # noqa: BLE001
                pass
        buf = bytearray()
        i += 1
    if len(buf) >= 2:
        try:
            out.append(buf.decode("gbk"))
        except Exception:  # noqa: BLE001
            pass
    return out


def runs_utf16(data):
    out = []
    buf = []
    i = 0
    n = len(data) - (len(data) % 2)
    while i < n:
        u = data[i] | (data[i + 1] << 8)
        if (0x20 <= u <= 0x7E) or (0x4E00 <= u <= 0x9FFF) or (0x3000 <= u <= 0x303F) \
                or (0xFF00 <= u <= 0xFFEF) or u in (0x2018, 0x2019, 0x201C, 0x201D):
            buf.append(u)
            i += 2
            continue
        if len(buf) >= 2:
            out.append("".join(chr(c) for c in buf))
        buf = []
        i += 2
    if len(buf) >= 2:
        out.append("".join(chr(c) for c in buf))
    return out


def main():
    path = sys.argv[1]
    key = sys.argv[2]
    win = int(sys.argv[3]) if len(sys.argv) > 3 else 3000
    with open(path, "rb") as fh:
        data = fh.read()
    print("file=%s size=%d key=%s win=%d" % (path, len(data), key, win))

    for enc, extractor in (("gbk", runs_gbk), ("utf-16-le", runs_utf16)):
        try:
            raw = key.encode(enc)
        except Exception:  # noqa: BLE001
            continue
        offs = []
        start = 0
        while True:
            i = data.find(raw, start)
            if i < 0:
                break
            offs.append(i)
            start = i + 1
        if not offs:
            continue
        print("\n===== %s 命中 %d 处 =====" % (enc, len(offs)))
        for off in offs[:6]:
            lo = max(0, off - win)
            hi = min(len(data), off + win)
            segs = extractor(data[lo:hi])
            print("\n--- offset 0x%X 附近 %d 个文本段 ---" % (off, len(segs)))
            for s in segs:
                mark = "  <<<" if key in s else ""
                print("   %s%s" % (s[:120], mark))


if __name__ == "__main__":
    main()
