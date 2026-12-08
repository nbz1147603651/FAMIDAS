import json, os, math
ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
for rel in (r"左幅\2 静力计算\桩柱式桥台2-静力计算模型.json", r"右幅\2 静力计算\薄壁桥台3-静力计算模型.json"):
    a = json.load(open(os.path.join(ROOT, rel), "rb"))
    print("=====", rel)
    for sm in a["modelList"]:
        for line in sm["bridgeModel"]["controlLines"]:
            pl = line.get("pl2D", {}) or {}
            c = pl.get("Curve", [])
            L = math.dist([c[0]["X"], c[0]["Y"], c[0]["Z"]], [c[-1]["X"], c[-1]["Y"], c[-1]["Z"]]) if len(c) > 1 else 0
            print(f"   {line['name']:<24} 局部长={L:.3f} workPlane={pl.get('workPlane')!r} originZ={pl.get('origin',{}).get('Z')}")
        for g in sm["bridgeModel"]["beamGJGroup"]:
            print(f"   构件 {g['beamInfo']['name']:<20} 节点={len(g['nodesInGJ'])} 模板={g['beamInfo'].get('GJTemplate')!r} check={g['beamInfo'].get('checkType')!r}")
