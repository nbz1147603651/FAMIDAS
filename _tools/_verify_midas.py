import os, json
root = r"D:\VScode_mac\FAMIDAS\midas-help"
ok = True
for prod in ("CivilNX","CivilDesigner","GSD","PBIM"):
    p = os.path.join(root, prod)
    htm, md, empty, missing = [], [], [], []
    for dirpath, _d, files in os.walk(p):
        for f in files:
            fp = os.path.join(dirpath, f)
            low = f.lower()
            if low.endswith((".htm",".html")):
                htm.append(fp)
                if not os.path.exists(os.path.splitext(fp)[0] + ".md"):
                    missing.append(fp)
            elif low.endswith(".md") and f not in ("INDEX.md","_report.md"):
                md.append(fp)
                if os.path.getsize(fp) == 0:
                    empty.append(fp)
    idx = os.path.exists(os.path.join(p,"INDEX.md"))
    man = os.path.exists(os.path.join(p,"manifest.json"))
    csvf = os.path.exists(os.path.join(p,"topics.csv"))
    rep = os.path.exists(os.path.join(p,"_report.md"))
    mj = json.load(open(os.path.join(p,"manifest.json"), encoding="utf-8"))
    print("%-14s htm=%-4d md=%-4d missingMd=%-3d emptyMd=%-3d INDEX=%s manifest=%s(pages=%d,toc=%d) csv=%s report=%s" % (
        prod, len(htm), len(md), len(missing), len(empty), idx, man, mj["page_count"], mj["toc_count"], csvf, rep))
    if missing or empty or not (idx and man and csvf and rep):
        ok = False
pdfdir = os.path.join(root,"PDF")
for f in sorted(os.listdir(pdfdir)):
    fp = os.path.join(pdfdir,f)
    print("PDF %-45s %6.1f KB" % (f, os.path.getsize(fp)/1024))
print("ALL OK" if ok else "PROBLEMS FOUND")
