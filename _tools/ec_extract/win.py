# -*- coding: utf-8 -*-
"""Pull N-line windows around anchor regexes from recon files."""
import os, re, sys, json
RECON = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\recon"
def windows(key, anchors, before=2, after=26, out=None):
    lines = open(os.path.join(RECON, key+".txt"), encoding="utf-8").read().split("\n")
    picked=[]
    used=[]
    for pat, b, a in anchors:
        rx = re.compile(pat)
        hit=None
        for i,l in enumerate(lines):
            if rx.search(l):
                hit=i; break
        if hit is None:
            picked.append(f"### ANCHOR NOT FOUND: {pat}"); continue
        if used and hit < used[-1]+3 and any(hit>=u and hit<=u+40 for u in used):
            pass
        used.append(hit)
        picked.append(f"### ANCHOR {pat}  (recon line {hit+1})")
        picked.extend(lines[max(0,hit-b): hit+a])
        picked.append("")
    txt="\n".join(picked)
    if out:
        open(out,"w",encoding="utf-8").write(txt)
        print("wrote",out,len(txt))
    else:
        print(txt)
if __name__=="__main__":
    cfg=json.load(open(sys.argv[1],encoding="utf-8-sig"))
    windows(cfg["key"], [tuple(x) for x in cfg["anchors"]], cfg.get("before",2), cfg.get("after",26), cfg.get("out"))
