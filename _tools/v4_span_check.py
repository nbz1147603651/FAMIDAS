import json, os
ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
p = os.path.join(ROOT, r"左幅\2 静力计算\等高通用箱梁1.json")
d = json.load(open(p, "rb"))
sm = d["modelList"][0]
g = sm["bridgeModel"]["beamGJGroup"][0]
nodes = g["nodesInGJ"]
xs = [n["beginDist"] for n in nodes]
print("主梁节点数", len(nodes), "beginDist 范围", min(xs), max(xs))
spans = [n["beginDist"] for n in nodes if n.get("bSpanLine")]
print("bSpanLine 节点里程", spans)
print("特殊节点", [(n.get("specialName"), n["beginDist"]) for n in nodes if n.get("specialName")])
# 钢束
for grp in sm.get("tendons", []):
    for t in grp.get("m_tendonList", []):
        pts = t.get("m_points", [])
        print("钢束", t["m_name"], "layouts", len(t.get("m_layouts", [])), "控制点", [(p["m_xRefLine"], p["m_xOffset"], p["m_yRefLine"], p["m_yOffset"], p["m_dRadius"]) for p in pts])
# 支座节点里程
for st in sm["constructionList"][:1]:
    for b in st.get("m_data_boundary_support", []):
        print("支座", b["name"], b["node"], b["seat"])
