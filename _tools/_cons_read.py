import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
tot=0; ok=0
for b in d["bridges"]:
    for r in b.get("consistency") or []:
        tot+=1; ok+= 1 if r["ok"] else 0
        if not r["ok"]:
            print("  不一致:", b["bridge_name"], r)
print("自校验：%d/%d 桥幅一致" % (ok, tot))
print("构件部位分布:", sorted({(c["part"],c["kind"]) for c in d["components"]}))
