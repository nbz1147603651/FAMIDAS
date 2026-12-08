# -*- coding: utf-8 -*-
"""Formula reconstructor v3: block-level, attaches sub/superscript spans to parent base span."""
import fitz, os, re, sys, json
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
FILES = {
 "EN1990": r"Eurocode 0\BS EN 1990 2002.pdf",
 "EN1990_NA": r"Eurocode 0\NA to BS EN 1990 2002.pdf",
 "EN1991-1-1": r"Eurocode 1\BS EN 1991-1-1 2002.pdf",
 "EN1991-1-3": r"Eurocode 1\BS EN 1991-1-3 2003.pdf",
 "EN1991-1-4": r"Eurocode 1\BS EN 1991-1-4 2005.pdf",
 "EN1991-1-5": r"Eurocode 1\BS EN 1991-1-5 2003.pdf",
 "EN1991-2":  r"Eurocode 1\BS EN 1991-2 2003.pdf",
 "EN1991-4":  r"Eurocode 1\BS EN 1991-4 2006.pdf",
 "EN1992-1-1":r"Eurocode 2\BS EN 1992-1-1 2004.pdf",
 "EN1992-1-1_NA": r"Eurocode 2\NA to BS EN 1992-1-1 2004.pdf",
 "EN1992-2":  r"Eurocode 2\BS EN 1992-2 2005.pdf",
 "EN1992-3":  r"Eurocode 2\BS EN 1992-3 2006.pdf",
 "EN1993-1-1":r"Eurocode 3\BS EN 1993-1-1 2005.pdf",
 "EN1997-1":  r"Eurocode 7\BS EN 1997-1 2004.pdf",
}
WMPAT = [re.compile(r"Licensed Copy"), re.compile(r"Nanyang Tech University Library")]

def clean(t):
    for p in WMPAT: t = p.sub("", t)
    return t

def reconstruct(key, phys):
    doc = fitz.open(os.path.join(SRC, FILES[key])); page = doc[phys-1]
    d = page.get_text("dict"); blocks=[]
    for b in d["blocks"]:
        if b.get("type")!=0: continue
        spans=[]
        for l in b["lines"]:
            for s in l["spans"]:
                t=clean(s["text"])
                if not t.strip(): continue
                spans.append({"t":s["text"],"size":round(s["size"],2),
                              "x0":s["bbox"][0],"x1":s["bbox"][2],
                              "y0":s["bbox"][1],"y1":s["bbox"][3],"font":s["font"]})
        if not spans: continue
        # base size = size with max total chars
        cnt={}
        for s in spans: cnt[s["size"]]=cnt.get(s["size"],0)+len(s["t"])
        base=max(cnt, key=lambda k:cnt[k])
        base_spans=[s for s in spans if s["size"]>=base-0.3]
        small=[s for s in spans if s["size"]<base-0.3]
        # rows from base spans
        rows=[]
        for s in sorted(base_spans,key=lambda s:(s["y0"],s["x0"])):
            hit=None
            for r in rows:
                if abs(r["y"]-s["y0"])<=2.2: hit=r; break
            if hit is None: rows.append({"y":s["y0"],"items":[s]})
            else:
                hit["items"].append(s)
                bs=[i for i in hit["items"] if i["size"]>=base-0.3]
                hit["y"]=sum(i["y0"] for i in bs)/len(bs)
        rows.sort(key=lambda r:r["y"])
        # attach small spans
        for s in small:
            if not rows: break
            # nearest row by y0
            r=min(rows,key=lambda r:abs(r["y"]-s["y0"]))
            its=sorted(r["items"],key=lambda i:i["x0"])
            prev=None
            for i in its:
                if i["x1"]<=s["x0"]+0.6: prev=i
            if prev is None: prev=its[0] if its else None
            if prev is None: continue
            prev.setdefault("sub",[]).append(s)
        out=[]
        for r in rows:
            its=sorted(r["items"],key=lambda i:i["x0"])
            txt=""
            for i in its:
                txt+=i["t"]
                for s in sorted(i.get("sub",[]),key=lambda z:z["x0"]):
                    if s["y1"]> i["y1"]+0.8: txt+="_{"+s["t"]+"}"
                    elif s["y1"]< i["y1"]-0.8: txt+="^{"+s["t"]+"}"
                    else: txt+="_"+s["t"]
            out.append((round(r["y"],1), txt))
    doc.close()
    return out

if __name__=="__main__":
    key=sys.argv[1]; phys=int(sys.argv[2])
    filt=sys.argv[3] if len(sys.argv)>3 and sys.argv[3]!="-" else None
    for y,line in reconstruct(key,phys):
        if filt and filt not in line: continue
        print(f"[{y:7.1f}] {line}")
