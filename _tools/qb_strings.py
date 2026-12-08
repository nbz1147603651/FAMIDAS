# -*- coding: utf-8 -*-
"""从指定 PE 文件中提取含「桥博」的字符串（GBK 与 UTF-16LE），用于定位 UI/命令线索。

只读。用法: python qb_strings.py <file> [<file> ...]
"""
import re
import sys

KEYS = ["桥博", "V4", "批量", "导出"]


def gbk_strings(data, minlen=4):
    # 允许 GBK 双字节，ASCII 可打印
    out = []
    for m in re.finditer(rb"(?:[\x20-\x7e]|[\x81-\xfe][\x40-\xfe]){%d,}" % minlen, data):
        raw = m.group(0)
        try:
            s = raw.decode("gbk")
        except UnicodeDecodeError:
            continue
        out.append((m.start(), s))
    return out


def u16_strings(data, minlen=4):
    out = []
    pat = rb"(?:[\x20-\x7e]\x00|[\x00-\xff][\x4e-\x9f]){%d,}" % minlen
    for m in re.finditer(pat, data):
        raw = m.group(0)
        try:
            s = raw.decode("utf-16-le")
        except UnicodeDecodeError:
            continue
        out.append((m.start(), s))
    return out


def main():
    for path in sys.argv[1:]:
        with open(path, "rb") as f:
            data = f.read()
        print(f"===== {path} ({len(data)} B) =====")
        seen = set()
        for enc, lst in (("GBK", gbk_strings(data)), ("U16", u16_strings(data))):
            for off, s in lst:
                if "桥博" in s and (enc, s) not in seen:
                    seen.add((enc, s))
                    print(f"[{enc}] @{off}: {s[:200]}")


if __name__ == "__main__":
    main()
