# -*- coding: utf-8 -*-
"""核实若干推断：类标记结构、桥幅对象附近的名称、第二个项目、CArchive 引用标记。

只读。用法: python _verify_claims.py <xxx.bdn>
"""
import io
import re
import struct
import sys
import zipfile
import collections

import olefile

GBK = re.compile(rb"(?:[\xb0-\xf7][\xa1-\xfe]){2,}")
CLS = re.compile(rb"^C[PT][0-9]_[A-Za-z0-9_]{2,40}$")


def gbk_list(buf):
    out = []
    for m in GBK.finditer(buf):
        try:
            out.append(m.group(0).decode("gbk"))
        except UnicodeDecodeError:
            pass
    return out


def main():
    src = sys.argv[1]
    z = zipfile.ZipFile(src)
    inner = [n for n in z.namelist() if n.lower().endswith(".bdn")][0]
    ole = olefile.OleFileIO(io.BytesIO(z.read(inner)))
    raw = ole.openstream(["P1Manager"]).read()
    print("P1Manager %d 字节" % len(raw))

    # ---- 1) 类标记解析：FF FF + schema(u16) + len(u16) + 类名 ----
    tags = []
    i = 0
    n = len(raw)
    while True:
        i = raw.find(b"\xff\xff", i)
        if i < 0 or i + 6 > n:
            break
        schema, ln = struct.unpack_from("<HH", raw, i + 2)
        if 0 < ln <= 64 and i + 6 + ln <= n:
            name = raw[i + 6:i + 6 + ln]
            if CLS.match(name):
                tags.append((i, schema, ln, name.decode("ascii")))
        i += 2
    print("=== 可解析的类标记 %d 个（0xFFFF 总出现 %d 次） ===" % (len(tags), raw.count(b"\xff\xff")))
    cnt = collections.Counter(t[3] for t in tags)
    for k, v in cnt.most_common():
        print("  %-28s %d" % (k, v))
    schemas = collections.Counter(t[1] for t in tags)
    print("  schema 分布:", dict(schemas))

    # ---- 2) 每个 CP1_BridgeFu 标记后 300 字节内的 GBK 串 ----
    print("=== CP1_BridgeFu 标记后的名称候选 ===")
    for off, schema, ln, name in tags:
        if name != "CP1_BridgeFu":
            continue
        seg = raw[off + 6 + ln: off + 6 + ln + 300]
        print("  @0x%08x schema=%d  -> %s" % (off, schema, gbk_list(seg)[:12]))

    # ---- 3) 第二个项目 ----
    print("=== '新项目' 在 P1Manager 中的出现 ===")
    for s in ("新项目", "新项目(2)", "金银岛中桥", "柬埔寨湄公河大桥", "左幅", "右幅"):
        print("  %-16s %d" % (s, raw.count(s.encode("gbk"))))

    print("=== 项目-新项目(2)-* 与顶层同名条目对比 ===")
    for e in sorted(ole.listdir(streams=True, storages=False)):
        path = "/".join(e)
        if not path.startswith("项目-新项目(2)-"):
            continue
        twin = path[len("项目-新项目(2)-"):]
        a = ole.openstream(e).read()
        try:
            b = ole.openstream([twin]).read()
        except Exception:
            b = None
        same = (a == b) if b is not None else None
        print("  %-46s %4d B  顶层同名 %s  内容相同=%s" % (path, len(a), (len(b) if b is not None else "无"), same))
        if b is not None and not same:
            print("      新项目(2): %s" % gbk_list(a)[:10])
            print("      顶层    : %s" % gbk_list(b)[:10])

    # ---- 4) CArchive 引用标记出现情况（仅统计，语义未验证） ----
    print("=== 引用标记统计（语义未验证） ===")
    w7fff = 0
    whigh = 0
    for off in range(0, n - 1, 2):
        w = raw[off] | (raw[off + 1] << 8)
        if w == 0x7FFF:
            w7fff += 1
        elif w & 0x8000:
            whigh += 1
    print("  u16==0x7FFF: %d   u16 含高位(0x8000|idx 形态): %d" % (w7fff, whigh))


if __name__ == "__main__":
    main()
