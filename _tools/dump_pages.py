#!/usr/bin/env python3
"""Dump selected key pages for building the digest."""
import json
import os
import sys

OUT = r"D:\VScode_mac\FAMIDAS\midas-api"
man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
pages = man["pages"]

for key in sys.argv[1:]:
    cands = [p for p in pages if key in p["title"]]
    if not cands:
        print("### NOT FOUND:", key)
        continue
    p = cands[0]
    md = open(os.path.join(OUT, p["md"]), encoding="utf-8").read()
    print("#" * 25, p["title"], "#" * 25)
    print(md)
    print()
