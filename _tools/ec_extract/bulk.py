# -*- coding: utf-8 -*-
"""Bulk reconstruct pages -> per-standard readable files (page markers included)."""
import os, re, json, fitz
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
FILES = {
 "EN1990": r"Eurocode 0\BS EN 1990 2002.pdf",
 "EN1990_NA": r"Eurocode 0\NA to BS EN 1990 2002.pdf",
 "EN1991-1-5": r"Eurocode 1\BS EN 1991-1-5 2003.pdf",
 "EN1991-2":  r"Eurocode 1\BS EN 1991-2 2003.pdf",
 "EN1992-1-1":r"Eurocode 2\BS EN 1992-1-1 2004.pdf",
 "EN1992-1-1_NA": r"Eurocode 2\NA to BS EN 1992-1-1 2004.pdf",
 "EN1992-2":  r"Eurocode 2\BS EN 1992-2 2005.pdf",
 "EN1992-3":  r"Eurocode 2\BS EN 1992-3 2006.pdf",
 "EN1993-1-1":r"Eurocode 3\BS EN 1993-1-1 2005.pdf",
 "EN1997-1":  r"Eurocode 7\BS EN 1997-1 2004.pdf",
}
OFFSET={"EN1990":2}; DEFAULT=4
def clean(t):
    t=re.sub(r"Licensed Copy.*?\(c\) BSI","",t,flags=re.S)
    t=re.sub(r"Nanyang Tech University Library","",t)
    return t
def reconstruct_page(page):
    d=page.get_text("dict"); out=[]
    for b in d["blocks"]:
        if b.get("type")!=0: continue
        spans=[]
        for l in b["lines"]:
            for s in l["spans"]:
                t=clean(s["text"])
                if not t.strip(): continue
                spans.append({"t":s["text"],"size":round(s["size"],2),"x0":s["bbox"][0],"x1":s["bbox"][2],
                              "y0":s["bbox"][1],"y1":s["bbox"][3]})
        if not spans: continue
        cnt={}
        for s in spans: cnt[s["size"]]=cnt.get(s["size"],0)+len(s["t"])
        base=max(cnt,key=lambda k:cnt[k])
        bs=[s for s in spans if s["size"]>=base-0.3]
        small=[s for s in spans if s["size"]<base-0.3]
        rows=[]
        for s in sorted(bs,key=lambda s:(s["y0"],s["x0"])):
            hit=None
            for r in rows:
                if abs(r["y"]-s["y0"])<=2.2: hit=r;break
            if hit is None: rows.append({"y":s["y0"],"items":[s]})
            else:
                hit["items"].append(s)
                q=[i for i in hit["items"] if i["size"]>=base-0.3]
                hit["y"]=sum(i["y0"] for i in q)/len(q)
        rows.sort(key=lambda r:r["y"])
        for s in small:
            if not rows: break
            r=min(rows,key=lambda r:abs(r["y"]-s["y0"]))
            its=sorted(r["items"],key=lambda i:i["x0"]); prev=None
            for i in its:
                if i["x1"]<=s["x0"]+0.6: prev=i
            if prev is None and its: prev=its[0]
            if prev is not None: prev.setdefault("sub",[]).append(s)
        for r in rows:
            its=sorted(r["items"],key=lambda i:i["x0"]); txt=""
            for i in its:
                txt+=i["t"]
                for s in sorted(i.get("sub",[]),key=lambda z:z["x0"]):
                    if s["y1"]>i["y1"]+0.8: txt+="_{"+s["t"]+"}"
                    elif s["y1"]<i["y1"]-0.8: txt+="^{"+s["t"]+"}"
                    else: txt+="_"+s["t"]
            out.append((r["y"],txt))
    out.sort(key=lambda z:z[0])
    return [t for _,t in out]
RANGES={
 "EN1990":[(40,50),(60,80)],
 "EN1990_NA":[(1,10)],
 "EN1991-1-5":[(20,32)],
 "EN1991-2":[(34,66)],
 "EN1992-1-1":[(30,46),(52,60),(66,100),(100,116),(116,146)],
 "EN1992-1-1_NA":[(1,26)],
 "EN1992-2":[(16,60)],
 "EN1992-3":[(13,28)],
 "EN1993-1-1":[(13,80)],
 "EN1997-1":[(13,40),(45,75),(100,140)],
}
os.makedirs(os.path.join(OUT,"recon"),exist_ok=True)
for key,rngs in RANGES.items():
    doc=fitz.open(os.path.join(SRC,FILES[key])); off=OFFSET.get(key,DEFAULT)
    parts=[]
    for a,b in rngs:
        for p in range(a,min(b,doc.page_count)+1):
            lines=reconstruct_page(doc[p-1])
            parts.append(f"\n===== PDF p{p} (printed p{p-off}) =====")
            parts.extend(lines)
    fp=os.path.join(OUT,"recon",f"{key}.txt")
    open(fp,"w",encoding="utf-8").write("\n".join(parts))
    doc.close()
    print(f"{key:16s} -> {fp}  ({len(parts)} lines)")
