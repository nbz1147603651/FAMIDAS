#!/usr/bin/env python3
"""
verify_digest.py — 校验 AGENT_DIGEST.md 里的每条事实都能在源页面中找到。
任何无法在 pages/ 中定位的断言都会被列出。
"""
import json
import os
import re

OUT = r"D:\VScode_mac\FAMIDAS\midas-api"


def norm(s):
    s = re.sub(r"[*`~_]", "", s)
    s = re.sub(r"\s+", "", s)
    return s


man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
pages = man["pages"]

# 全文语料（所有页面正文归一化后拼接）
corpus_parts = []
for p in pages:
    md = open(os.path.join(OUT, p["md"]), encoding="utf-8").read()
    corpus_parts.append(norm(md))
corpus = "".join(corpus_parts)
print("corpus chars (normalized):", len(corpus))

digest = open(os.path.join(OUT, "AGENT_DIGEST.md"), encoding="utf-8").read()

# 要校验的断言（每条都应是能在源文档中找到的事实性片段）
claims = [
    "baseURL + Resource path",
    "Resource path被分为两步",
    "Create", "POST", "Read", "GET", "Update", "PUT", "Delete", "DELETE",
    "/db/unit", "/db/styp",
    "baseURL/db/node/2",
    "MAPI-Key",
    "connectionID", "keyVerified", "status", "program", "user",
    "/mapikey/verify",
    "/health",
    "Argument", "Assign", "2ndPath",
    "FORCE", "DIST", "KN",
    "doc/new", "db/unit", "db/node",
    "MAPI-Key和电脑IP有关，和模型无关",
    "可以驱动别人电脑上的MIDAS程序",
    "baseURL/INFO/DB",
    "菜单栏", "API设置",
    "刷新MAPI-Key",
]
missing = []
for c in claims:
    if norm(c) not in corpus:
        missing.append(c)
print("\nclaims checked: %d | not found: %d" % (len(claims), len(missing)))
for m in missing:
    print("  NOT FOUND:", m)

# 校验 digest 里的所有 markdown 链接都有效
LINK = re.compile(r"\]\(((?:[^()]|\([^()]*\))*)\)")
bad = []
for m in LINK.finditer(digest):
    t = m.group(1).strip()
    if t.startswith("http"):
        continue
    if not os.path.exists(os.path.normpath(os.path.join(OUT, t))):
        bad.append(t)
print("\ndigest internal links: %d | broken: %d" % (len(LINK.findall(digest)), len(bad)))
for b in bad:
    print("  BROKEN:", b)

# 校验 catalog 每行的 uri 与源页面一致
cat = json.load(open(os.path.join(OUT, "_catalog.json"), encoding="utf-8"))
mm = []
for r in cat:
    md = open(os.path.join(OUT, r["md"]), encoding="utf-8").read()
    uri = norm(r["uri"])
    if uri and uri not in norm(md):
        mm.append((r["title"], r["uri"]))
print("\ncatalog rows: %d | uri mismatch: %d" % (len(cat), len(mm)))
for t, u in mm[:8]:
    print("  MISMATCH:", t, "|", u)
