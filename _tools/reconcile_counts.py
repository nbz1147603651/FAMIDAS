#!/usr/bin/env python3
"""Reconcile per-corpus counts before building any unified index."""
import hashlib
import json
import os
import re
from collections import Counter

FAM = r"D:\VScode_mac\FAMIDAS"

def walk(root):
    out = []
    for dp, dn, fn in os.walk(root):
        for f in fn:
            out.append(os.path.join(dp, f))
    return out

print("=" * 72)
print("1) 帮助文本 counts")
print("=" * 72)
ht = os.path.join(FAM, "帮助文本")
idx = json.load(open(os.path.join(ht, "方案设计师2026帮助_索引.json"), encoding="utf-8"))
entries = idx["entries"]
print("  _索引.json entries      :", len(entries))
print("  entries with 'file' key :", sum(1 for e in entries if e.get("file")))
print("  distinct no values      :", len({e.get("no") for e in entries if e.get("no")}))
pages_dir = os.path.join(ht, "页面")
sec_dir = os.path.join(ht, "章节")
print("  页面\\*.md               :", len([f for f in os.listdir(pages_dir) if f.endswith(".md")]))
print("  章节\\*.md               :", len([f for f in os.listdir(sec_dir) if f.endswith(".md")]))
# how many entries point at 页面/ vs 章节/
by_dir = Counter((e.get("file") or "").split("/")[0] for e in entries)
print("  entries by target dir   :", dict(by_dir))
# duplicate files referenced?
files = [e.get("file") for e in entries if e.get("file")]
print("  distinct target files   :", len(set(files)))
dup = [f for f, c in Counter(files).items() if c > 1]
print("  files referenced twice  :", len(dup), dup[:5])

print()
print("=" * 72)
print("2) 方案设计师 raw vs midas-help root copy")
print("=" * 72)
raw = os.path.join(FAM, "方案设计师2026帮助_raw")
mh_root = os.path.join(FAM, "midas-help")
# identify the Chinese-named dirs in midas-help root (the other session's 方案设计师 copy)
chinese_dirs = []
for d in os.listdir(mh_root):
    p = os.path.join(mh_root, d)
    if os.path.isdir(p) and not re.match(r"^(CivilNX|CivilDesigner|GSD|PBIM|PDF)$", d) and not d.startswith("$"):
        chinese_dirs.append(d)
raw_files = walk(raw)
mh_files = []
for d in chinese_dirs:
    mh_files.extend(walk(os.path.join(mh_root, d)))
print("  方案设计师2026帮助_raw      :", len(raw_files), "files")
print("  midas-help 根中文目录合计   :", len(mh_files), "files across", len(chinese_dirs), "dirs")

def rel_set(files, base):
    return {os.path.relpath(f, base) for f in files}

rs = rel_set(raw_files, raw)
ms = rel_set(mh_files, mh_root)
print("  raw rel set size          :", len(rs))
print("  midas-help rel set size    :", len(ms))
print("  identical relative sets?  :", rs == ms)
print("  in raw not in midas-help   :", len(rs - ms))
print("  in midas-help not in raw   :", len(ms - rs))
for x in list(rs - ms)[:5]:
    print("      only-in-raw:", x)
for x in list(ms - rs)[:5]:
    print("      only-in-mh :", x)

# content hash comparison on a sample of common files
common = sorted(rs & ms)
print("  common relative paths     :", len(common))
def h(p):
    with open(p, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()
same = diff = missing = 0
samples = common[:120]
for rel in samples:
    a = os.path.join(raw, rel)
    b = os.path.join(mh_root, rel)
    if not (os.path.exists(a) and os.path.exists(b)):
        missing += 1
        continue
    if h(a) == h(b):
        same += 1
    else:
        diff += 1
        if diff <= 3:
            print("      DIFFERS:", rel)
print("  sampled %d: identical=%d differs=%d missing=%d" % (len(samples), same, diff, missing))

print()
print("=" * 72)
print("3) per-corpus page counts (source of truth = files on disk)")
print("=" * 72)
for name, path, pattern in [
    ("midas-help/CivilNX", os.path.join(FAM, "midas-help", "CivilNX"), ".md"),
    ("midas-help/CivilDesigner", os.path.join(FAM, "midas-help", "CivilDesigner"), ".md"),
    ("midas-help/GSD", os.path.join(FAM, "midas-help", "GSD"), ".md"),
    ("midas-help/PBIM", os.path.join(FAM, "midas-help", "PBIM"), ".md"),
    ("midas-help/PDF", os.path.join(FAM, "midas-help", "PDF"), ".md"),
    ("midas-api/pages", os.path.join(FAM, "midas-api", "pages"), ".md"),
]:
    n = len([f for f in walk(path) if f.endswith(pattern)])
    print("  %-26s %5d .md" % (name, n))
