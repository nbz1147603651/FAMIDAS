# -*- coding: utf-8 -*-
"""从索引器输出统计每桥/每桥幅的构件分布，为 GUI 导出清单做准备。只读。"""
import json
import sys
from collections import Counter, defaultdict

p = sys.argv[1]
d = json.load(open(p, encoding="utf-8"))

print("bridges=%d sides=%d components=%d" % (len(d["bridges"]), len(d["sides"]), len(d["components"])))
print("audit:", json.dumps(d.get("audit"), ensure_ascii=False))

print("\n--- sides ---")
for s in d["sides"]:
    print("  %-10s oid=%-8s cls=%-22s comps=%d" % (
        s["name"], s.get("oid"), str(s.get("cls"))[:22], len(s.get("components") or [])))

print("\n--- components: part/type/cls 分布 ---")
c = Counter()
for comp in d["components"]:
    c[(comp.get("part"), comp.get("type"), comp.get("cls"))] += 1
for k, v in sorted(c.items(), key=lambda x: (-x[1], str(x[0]))):
    print("  %-14s %-16s %-26s %d" % (str(k[0]), str(k[1]), str(k[2]), v))

print("\n--- 每桥幅：上部 / 下部 计数 ---")
by_side = defaultdict(list)
for comp in d["components"]:
    by_side[comp.get("side")].append(comp)
for s in d["sides"]:
    comps = by_side.get(s["name"], [])
    up = [x for x in comps if x.get("part") == "上部结构"]
    lo = [x for x in comps if x.get("part") == "下部结构"]
    other = [x for x in comps if x.get("part") not in ("上部结构", "下部结构")]
    print("  %-10s 共%3d  上部%3d  下部%3d  其他%d" % (s["name"], len(comps), len(up), len(lo), len(other)))
    for x in comps:
        print("      %-22s %-10s %-14s %s" % (x["name"], str(x.get("part")), str(x.get("type")), str(x.get("cls"))))
    if other:
        print("      [其他] " + ", ".join("%s/%s" % (x["name"], x.get("part")) for x in other))

print("\n--- bridges: side_map / 一致性 ---")
for b in d["bridges"]:
    print("  %-28s sides=%s  consistency=%s" % (
        str(b.get("bridge_name"))[:28], b.get("side_map"), b.get("consistency")))

print("\n--- 样例 component 全字段 ---")
if d["components"]:
    print(json.dumps(d["components"][0], ensure_ascii=False, indent=1))
