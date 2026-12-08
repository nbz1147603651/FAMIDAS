import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
print("=== 其它对象的类推断依据 ===")
for o in d["others"]:
    print("  oid=%-7d cls=%-24s %s" % (o["oid"], o["cls"], o["cls_src"]))
print("=== 构件的类推断依据 ===")
for c in d["components"]:
    print("  %-12s oid=%-7d cls=%-24s %s" % (c["name"], c["oid"], c["cls"], c["cls_src"]))
print("=== 桥幅对象 ===")
for s in d["sides"]:
    print("  %-6s oid=%s cls=%s %s" % (s["name"], s["oid"], s["cls"], s["cls_src"]))
