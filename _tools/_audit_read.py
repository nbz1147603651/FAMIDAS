import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
au=d["audit"]
print("自检: 构件判定不一致 %d/%d; 构件 %d, 落入桥幅 %d, 未归属 %d; 重名 %d" % (
  len(au["component_rule_mismatch"]), au["component_rule_checked"],
  au["components_total"], au["components_in_sides"],
  len(au["components_unattributed"]), len(au["duplicate_component_names"])))
for r in au["component_rule_mismatch"][:5]:
    print("   不一致:", r["oid"], hex(r["off"]), r["zeros"], (r["first"] or "")[:40])
for c in au["components_unattributed"][:5]:
    print("   未归属:", c["name"], c["oid"], c["side_hits"])
tot=ok=0
for b in d["bridges"]:
    for r in b.get("consistency") or []:
        tot+=1; ok+=1 if r["ok"] else 0
print("配置计数自校验: %d/%d" % (ok, tot))
