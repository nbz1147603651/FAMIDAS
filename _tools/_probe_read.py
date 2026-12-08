import json,sys
r=json.load(open(sys.argv[1],encoding="utf-8"))
s=r["json_samples"]
print("modelNames:",s["modelNames"])
print("sectionNames:",s["sectionNames"])
print("materialNames:",s["materialNames"])
print("tendonNames:",s["tendonNames"])
print("value_hits keys:",list(r.get("value_hits",{}).keys()))
print("marker_hits:",json.dumps(r["marker_hits"],ensure_ascii=False))
