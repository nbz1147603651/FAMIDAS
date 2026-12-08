# -*- coding: utf-8 -*-
"""Clause index restricted to BODY pages (printed page number numeric and >=1)."""
import os, re, json, collections
PAGES = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\pages"
pm = json.load(open(r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\_pagemap.json",encoding="utf-8"))
OFFSET = {"EN1990":2}; DEFAULT_OFFSET=4
CLAUSE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,4}(?:\(\d{1,2}\))?|[A-Z]\d{1,2}(?:\.\d{1,2}){0,4}(?:\(\d{1,2}\))?)\s+([A-Z][^\n]{2,90})")
idx = collections.defaultdict(dict)
for key in sorted(os.listdir(PAGES)):
    d = os.path.join(PAGES, key)
    if not os.path.isdir(d): continue
    off = OFFSET.get(key, DEFAULT_OFFSET)
    m = pm.get(key,{})
    # body starts at first page whose printed number is numeric >= 1
    bodypages=[p for pk,v in m.items() if v and str(v).isdigit() and int(v)>=1]
    if not bodypages: bodypages=list(range(1,200))
    start=min(int(x) for x in bodypages)
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".txt"): continue
        phys=int(fn[1:-4])
        if phys < start: continue
        txt=open(os.path.join(d,fn),encoding="utf-8").read()
        for line in txt.split("\n"):
            line=line.strip()
            mm=CLAUSE.match(line)
            if not mm: continue
            cl=mm.group(1); title=mm.group(2).strip()
            if len(title.split())>14: continue
            if cl not in idx[key]:
                idx[key][cl]={"title":title,"pdf_page":phys,"printed":phys-off}
json.dump(idx, open(r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\_clause_index.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
Q = {
 "EN1990": ["A2.1","A2.2.1","A2.2.2","A2.2.3","A2.2.4","A2.2.5","A2.2.6","A2.3.1","A2.3.2","A2.3.3","A2.4.1","A2.4.2","A2.4.3","A2.5","A2.6","A2.7","A2.8"],
 "EN1991-2": ["4.2","4.3.1","4.3.2","4.3.3","4.3.4","4.4","4.4.2","4.5","4.6","4.7","4.8","4.9","4.10","4.11","4.12","4.13"],
 "EN1991-4": ["4.1","4.2","4.3","5.1","5.2","5.3","5.4","5.5","5.6","5.7","6.1","6.2","6.3","6.4","6.5","6.6","6.7"],
 "EN1991-1-5": ["5.1","5.2","5.3","5.4","5.5","6.1"],
 "EN1992-1-1": ["3.1.3","3.1.4","3.1.5","3.1.6","3.1.7","3.2.3","3.2.4","3.2.7","5.5.4","5.8.3","5.8.4","5.8.5","5.8.6","5.10.1","6.1","6.2.2","6.2.3","6.3","6.4.2","6.4.3","6.4.4","6.4.5","6.4.6","7.2","7.3","7.4","8.2","8.3","8.4","8.5","9.2","9.3"],
 "EN1992-2": ["4.1","4.2","5.1","5.2","5.3","5.4","5.5","6.1","6.2","7.1","8.1","9.1"],
 "EN1992-3": ["5.1","5.2","6.1","6.2","7.1","8.1","9.1"],
 "EN1993-1-1": ["6.1","6.2","6.2.6","6.3","6.4","6.4.1","6.4.2"],
 "EN1997-1": ["8.1","8.2","8.3","8.4","8.5","9.1","9.2","7.2","7.3"],
}
out=[]
for k,lst in Q.items():
    out.append("======= "+k+"  (total indexed: %d)"%len(idx[k]))
    for c in lst:
        v=idx[k].get(c)
        out.append(f"  {c:12s} "+(f"pdf={v['pdf_page']:4d} printed={v['printed']:4d}  {v['title']}" if v else "NOT-FOUND"))
open(r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\_q_out.txt","w",encoding="utf-8").write("\n".join(out))
print("written")
