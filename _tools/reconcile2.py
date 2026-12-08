#!/usr/bin/env python3
"""Precise reconciliation: (a) 方案设计师 copy comparison incl. root files,
(b) 帮助文本 entry accounting."""
import hashlib
import json
import os
import re
from collections import Counter

FAM = r"D:\VScode_mac\FAMIDAS"
raw = os.path.join(FAM, "方案设计师2026帮助_raw")
mh = os.path.join(FAM, "midas-help")


def relfiles(base, include_root_files=False, skip_prefixes=()):
    out = set()
    for dp, dn, fn in os.walk(base):
        for f in fn:
            rel = os.path.relpath(os.path.join(dp, f), base)
            top = rel.split(os.sep)[0]
            if skip_prefixes and top in skip_prefixes:
                continue
            out.add(rel)
    return out


PRODUCT_DIRS = {"CivilNX", "CivilDesigner", "GSD", "PBIM", "PDF"}

# raw 全部
raw_set = relfiles(raw)
# midas-help 中属于「方案设计师副本」的部分：根级 CHM 文件 + 中文目录
mh_part = set()
for dp, dn, fn in os.walk(mh):
    for f in fn:
        rel = os.path.relpath(os.path.join(dp, f), mh)
        top = rel.split(os.sep)[0]
        if top in PRODUCT_DIRS:
            continue
        mh_part.add(rel)

print("=== 方案设计师：raw vs midas-help 中的副本 ===")
print("  raw 相对路径数            :", len(raw_set))
print("  midas-help 中副本相对路径数:", len(mh_part))
print("  完全相同?                 :", raw_set == mh_part)
print("  仅在 raw                  :", len(raw_set - mh_part))
for x in sorted(raw_set - mh_part)[:10]:
    print("      ", x)
print("  仅在 midas-help           :", len(mh_part - raw_set))
for x in sorted(mh_part - raw_set)[:10]:
    print("      ", x)

common = sorted(raw_set & mh_part)
print("  共同文件数                :", len(common))


def h(p):
    with open(p, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


same = diff = 0
diffs = []
for rel in common:
    a = os.path.join(raw, rel)
    b = os.path.join(mh, rel)
    try:
        if h(a) == h(b):
            same += 1
        else:
            diff += 1
            if len(diffs) < 8:
                diffs.append((rel, os.path.getsize(a), os.path.getsize(b)))
    except Exception as e:
        diff += 1
print("  全量内容比对: identical=%d differs=%d" % (same, diff))
for d in diffs:
    print("      DIFFERS: %s (%d vs %d bytes)" % d)

print()
print("=== 帮助文本 账目核对 ===")
ht = os.path.join(FAM, "帮助文本")
idx = json.load(open(os.path.join(ht, "方案设计师2026帮助_索引.json"), encoding="utf-8"))
entries = idx["entries"]
print("  entries 总数              :", len(entries))
no_file = [e for e in entries if not e.get("file")]
print("  无 file 字段的 entries     :", len(no_file))
for e in no_file:
    print("      no=%r title=%r depth=%s path=%r" % (e.get("no"), e.get("title"), e.get("depth"), e.get("path")))
withfile = [e for e in entries if e.get("file")]
print("  有 file 的 entries         :", len(withfile))
nos = [e.get("no") for e in entries if e.get("no")]
print("  有 no 的 entries           :", len(nos), " distinct:", len(set(nos)))
dups = [(n, c) for n, c in Counter(nos).items() if c > 1]
print("  重复 no                   :", len(dups), dups[:5])
print("  页面/ 文件数              :", len([f for f in os.listdir(os.path.join(ht, "页面")) if f.endswith(".md")]))
print("  章节/ 文件数              :", len([f for f in os.listdir(os.path.join(ht, "章节")) if f.endswith(".md")]))
# entries 的 path 是否都存在于 raw
missing_paths = [e["path"] for e in entries if e.get("path") and not os.path.exists(os.path.join(raw, e["path"]))]
print("  path 在 raw 中不存在的      :", len(missing_paths), missing_paths[:5])
# README 声称的数字
readme = open(os.path.join(ht, "README.md"), encoding="utf-8").read()
for line in readme.split("\n"):
    if "目录条目" in line or "实际页面" in line or "正文字符" in line:
        print("  README:", line.strip())
