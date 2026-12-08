#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_claims.py — 复算本层引用的外部断言（不修改任何源文件）。"""
import csv
import hashlib
import io
import json
import os
import re
from collections import Counter

FAM = r"D:\VScode_mac\FAMIDAS"
OUT = os.path.join(FAM, "MIDAS知识总纲")
report = []


def out(s=""):
    report.append(s)
    print(s)


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def relfiles(root):
    out_ = {}
    for r, d, fs in os.walk(root):
        for fn in fs:
            p = os.path.join(r, fn)
            out_[os.path.relpath(p, root)] = p
    return out_


# ---------------------------------------------------------------- 1. 两份 CHM 解包副本是否完全一致
out("=== 1. 方案设计师 CHM 两份解包副本一致性 ===")
A = relfiles(os.path.join(FAM, "方案设计师2026帮助_raw"))
B = relfiles(os.path.join(FAM, "midas-help"))
Bsub = {k: v for k, v in B.items()
        if not k.lower().endswith((".md", ".json", ".csv", ".txt"))
        and not k.startswith(("CivilNX", "CivilDesigner", "GSD", "PBIM", "PDF"))}
out("  A(方案设计师2026帮助_raw) 文件数 = %d" % len(A))
out("  B(midas-help 非帮助语料部分) 文件数 = %d" % len(Bsub))
same_set = set(A) == set(Bsub)
out("  相对路径集完全相同: %s" % same_set)
if same_set:
    diff = 0
    for k in A:
        if md5(A[k]) != md5(Bsub[k]):
            diff += 1
    out("  MD5 不一致文件数 = %d  → %s"
        % (diff, "两份内容完全一致" if diff == 0 else "存在差异"))
out()

# ---------------------------------------------------------------- 2. designer 索引 file 是否唯一
out("=== 2. 方案设计师索引 file 字段唯一性 ===")
idx = json.load(io.open(os.path.join(FAM, "帮助文本", "方案设计师2026帮助_索引.json"),
                        encoding="utf-8"))
es = idx["entries"]
withfile = [e for e in es if e.get("file")]
nofile = [e for e in es if not e.get("file")]
fc = Counter(e["file"] for e in withfile)
out("  entries=%d  有file=%d  无file(目录节点)=%d  唯一file=%d"
    % (len(es), len(withfile), len(nofile), len(fc)))
out("  file 字段重复项: %s" % ([k for k, v in fc.items() if v > 1] or "无"))
pc = Counter(e.get("path") for e in es)
dupp = {k: v for k, v in pc.items() if v > 1}
out("  path 字段重复 %d 组（源 CHM 的同一 HTML 被 TOC 多次引用，md 文件名各不相同）:" % len(dupp))
for k, v in dupp.items():
    out("    %d 次  path=%r" % (v, k))
out()

# ---------------------------------------------------------------- 3. CivilNX 失效链接/图片实测
out("=== 3. CivilNX 源文档失效链接与失效图片（实测） ===")


def check_dead(corpus_dir, page_glob="**/*.md"):
    """统计源文档里的失效内部链接 / 失效图片。

    关键：转换器把链接写成 **相对该 md 自身所在目录 + URL 百分号编码** 的形式，
    所以基准目录是 md 的父目录，且必须先 unquote。
    """
    from urllib.parse import unquote
    dead_link = 0
    dead_img = 0
    total_link = 0
    total_img = 0
    samples = []
    imsamples = []
    for r, d, fs in os.walk(corpus_dir):
        for fn in fs:
            if not fn.endswith(".md"):
                continue
            p = os.path.join(r, fn)
            txt = io.open(p, encoding="utf-8-sig", errors="replace").read()
            for m in re.finditer(r"!?\[[^\]]*\]\(([^)\s]+)\)", txt):
                tgt = unquote(m.group(1).split("#")[0].strip())
                if not tgt or tgt.startswith(("http://", "https://", "mailto:")):
                    continue
                isimg = txt[m.start()] == "!"
                if isimg:
                    total_img += 1
                else:
                    total_link += 1
                tp = os.path.normpath(os.path.join(r, tgt.replace("/", os.sep)))
                if not os.path.exists(tp):
                    if isimg:
                        dead_img += 1
                        if len(imsamples) < 5:
                            imsamples.append((fn, tgt))
                    else:
                        dead_link += 1
                        if len(samples) < 8:
                            samples.append((fn, tgt))
    return total_link, dead_link, total_img, dead_img, samples, imsamples


for cid, d in [("civilnx", os.path.join(FAM, "midas-help", "CivilNX")),
               ("civildesigner", os.path.join(FAM, "midas-help", "CivilDesigner")),
               ("gsd", os.path.join(FAM, "midas-help", "GSD")),
               ("pbim", os.path.join(FAM, "midas-help", "PBIM"))]:
    tl, dl, ti, di, s, ims = check_dead(d)
    out("  %-15s 链接 %d 条 / 失效 %d ；图片 %d 处 / 失效 %d" % (cid, tl, dl, ti, di))
    for x in s[:4]:
        out("        失效链接例: %s" % (x,))
    for x in ims[:3]:
        out("        失效图片例: %s" % (x,))
out()

# ---------------------------------------------------------------- 4. 链接 Markdown 危险字符
out("=== 4. 本层链接的 Markdown 敏感字符扫描 ===")
p = os.path.join(OUT, "主题映射.csv")
bad = []
pct = []
for r in csv.DictReader(io.open(p, encoding="utf-8-sig")):
    l = r["相对路径"]
    if not l:
        continue
    for ch in "[]|<>`":
        if ch in l:
            bad.append((r["语料id"], r["标题"], l))
    for m in re.finditer("%", l):
        if not re.match(r"^%[0-9A-Fa-f]{2}", l[m.start():m.start() + 3]):
            pct.append((r["语料id"], r["标题"], l))
out("  含 Markdown 敏感字符 [ ] | < > ` 的链接: %d" % len(bad))
for b in bad[:8]:
    out("     %s" % (b,))
out("  非法百分号转义: %d" % len(pct))
for b in pct[:8]:
    out("     %s" % (b,))
out()

# ---------------------------------------------------------------- 5. FAMIDAS 顶层散落文件
out("=== 5. FAMIDAS 顶层散落文件（不在任何语料目录内） ===")
for fn in sorted(os.listdir(FAM)):
    fp = os.path.join(FAM, fn)
    if os.path.isfile(fp):
        out("  %-40s %8d bytes" % (fn, os.path.getsize(fp)))
out()

with io.open(os.path.join(FAM, "_tools", "_verify_claims.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(report))
