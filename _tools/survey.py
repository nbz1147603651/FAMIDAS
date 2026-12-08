#!/usr/bin/env python3
"""Summarize corpus structure for building the agent-facing digest."""
import json
import os
from collections import Counter, defaultdict

OUT = r"D:\VScode_mac\FAMIDAS\midas-api"
man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
pages = man["pages"]
tree = {p["id"]: p for p in pages}

children = defaultdict(list)
for p in pages:
    children[p["parent"]].append(p)

print("=== top-level sections ===")
for c in children.get(None, []):
    sub = children.get(c["id"], [])
    desc = sum(x["chars"] for x in sub)
    print("  %-28s pages=%-4d direct_children=%-3d chars=%s"
          % (c["title"][:28], 1, len(sub), format(c["chars"], ",")))

print("\n=== depth distribution ===")
d = Counter(p["depth"] for p in pages)
for k in sorted(d):
    print("  depth %d: %d pages" % (k, d[k]))

print("\n=== level-2 sections under each top section ===")
for c in children.get(None, []):
    subs = children.get(c["id"], [])
    if not subs:
        continue
    print("\n## " + c["title"])
    for s in subs:
        n = len(children.get(s["id"], []))
        print("   %-42s %5d chars  (%d children)" % (s["title"][:42], s["chars"], n))

print("\n=== 20 largest pages ===")
for p in sorted(pages, key=lambda x: -x["chars"])[:20]:
    print("  %8d  %s" % (p["chars"], p["title"][:60]))

print("\n=== total ===")
print("  pages:", len(pages), " chars:", format(sum(p["chars"] for p in pages), ","))
