# -*- coding: utf-8 -*-
"""在安装目录的二进制里找菜单/命令文本，判断是否存在"批量导出桥博V4模型"入口。

MFC 资源串可能是 GBK（ANSI 构建）或 UTF-16LE（Unicode 构建），两种都扫。
只读，不写安装目录。
用法: python _menu_string_scan.py <安装目录> [关键字 ...]
"""
import os
import sys

DEFAULT_KEYS = ["批量", "桥博V4", "静力计算模型", "一键", "全桥", "整桥", "全部构件"]
EXTS = (".dll", ".exe", ".pyd", ".ocx", ".res")
MAX_FILES = 4000


def segments(text, key):
    """把解码后的文本按控制字符/替换字符切开，返回含 key 的片段。"""
    out = []
    buf = []
    for ch in text:
        o = ord(ch)
        if o < 0x20 or ch == "\ufffd" or o == 0x7F:
            if buf:
                out.append("".join(buf))
                buf = []
        else:
            buf.append(ch)
    if buf:
        out.append("".join(buf))
    return [s.strip() for s in out if key in s and len(s.strip()) >= 2]


def scan_file(path, keys, win=160):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except Exception:  # noqa: BLE001
        return []
    hits = []
    for key in keys:
        for enc in ("gbk", "utf-16-le"):
            try:
                raw = key.encode(enc)
            except Exception:  # noqa: BLE001
                continue
            start = 0
            while True:
                i = data.find(raw, start)
                if i < 0:
                    break
                start = i + 1
                lo = max(0, i - win)
                hi = min(len(data), i + win)
                chunk = data[lo:hi]
                try:
                    text = chunk.decode(enc, errors="replace")
                except Exception:  # noqa: BLE001
                    continue
                for seg in segments(text, key):
                    hits.append((key, enc, seg))
    return hits


def main():
    root = sys.argv[1]
    keys = sys.argv[2:] or DEFAULT_KEYS
    files = []
    for dirpath, _dirs, names in os.walk(root):
        for n in names:
            if n.lower().endswith(EXTS):
                files.append(os.path.join(dirpath, n))
    files.sort()
    print("扫描文件 %d 个（上限 %d）" % (len(files), MAX_FILES))
    files = files[:MAX_FILES]

    agg = {}
    for f in files:
        for key, enc, seg in scan_file(f, keys):
            agg.setdefault((key, seg), set()).add((os.path.basename(f), enc))

    print("命中唯一串 %d 条" % len(agg))
    for (key, seg), where in sorted(agg.items(), key=lambda x: (x[0][0], -len(x[1]))):
        w = ", ".join(sorted("%s[%s]" % (a, b) for a, b in where))
        print("\n[%s] %s" % (key, seg))
        print("    <- %s" % w[:300])


if __name__ == "__main__":
    main()
