import json, os, math
ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
g = json.load(open(os.path.join(ROOT, r"左幅\2 静力计算\等高通用箱梁1.json"), "rb"))
a = json.load(open(os.path.join(ROOT, r"左幅\2 静力计算\薄壁桥台1-静力计算模型.json"), "rb"))

def to_global(line):
    pl = line.get("pl2D", {}) or {}
    o = pl.get("origin", {}) or {}
    X = pl.get("XAxis", {}) or {}
    Y = pl.get("YAxis", {}) or {}
    zero = all(abs(X.get(k, 0.0)) < 1e-12 for k in "XYZ") and all(abs(Y.get(k, 0.0)) < 1e-12 for k in "XYZ")
    pts = []
    for c in pl.get("Curve", []):
        u, v, w = c.get("X", 0.0), c.get("Y", 0.0), c.get("Z", 0.0)
        if zero:
            pts.append((u, v, w))
        else:
            pts.append((o.get("X",0)+u*X.get("X",0)+v*Y.get("X",0),
                        o.get("Y",0)+u*X.get("Y",0)+v*Y.get("Y",0),
                        o.get("Z",0)+u*X.get("Z",0)+v*Y.get("Z",0)))
    return pts, zero

def dir_len(pts):
    d = [pts[-1][i]-pts[0][i] for i in range(3)]
    L = math.sqrt(sum(x*x for x in d))
    return ([x/L for x in d] if L > 0 else None), L

print("=== 主梁文件（Curve 即子模型坐标） ===")
for mi, sm in enumerate(g["modelList"]):
    for line in sm["bridgeModel"]["controlLines"]:
        pts, zero = to_global(line)
        d, L = dir_len(pts)
        print(f"  [{sm['name']:<12}] {line['name']:<10} 零轴={zero} 首={tuple(round(x,3) for x in pts[0])} 末={tuple(round(x,3) for x in pts[-1])} 长={L:.3f} 方向={tuple(round(x,4) for x in d) if d else None} 点数={len(pts)}")

print("=== 桥台文件（origin + u·XAxis + v·YAxis） ===")
for line in a["modelList"][0]["bridgeModel"]["controlLines"]:
    pts, zero = to_global(line)
    d, L = dir_len(pts)
    print(f"  {line['name']:<22} 首={tuple(round(x,3) for x in pts[0])} 末={tuple(round(x,3) for x in pts[-1])} 长={L:.3f} 方向={tuple(round(x,4) for x in d) if d else None}")

print("=== 方向关系 ===")
def first_line(sm, name):
    for l in sm["bridgeModel"]["controlLines"]:
        if l["name"] == name:
            return l
main = first_line(g["modelList"][0], "结构中心线")
p0 = g["modelList"][1]["bridgeModel"]["controlLines"][0]
cap = first_line(a["modelList"][0], "薄壁桥台1台帽中心线")
dm, Lm = dir_len(to_global(main)[0])
dp, Lp = dir_len(to_global(p0)[0])
dc, Lc = dir_len(to_global(cap)[0])
def ang(u, v):
    return math.degrees(math.acos(max(-1, min(1, sum(x*y for x, y in zip(u, v))))))
print(f"  主梁方向 {tuple(round(x,4) for x in dm)} 长 {Lm:.3f}")
print(f"  P0(主梁文件) {tuple(round(x,4) for x in dp)} 长 {Lp:.3f}  与主梁夹角 {ang(dm, dp):.2f}°")
print(f"  台帽(桥台文件) {tuple(round(x,4) for x in dc)} 长 {Lc:.3f}  与主梁夹角 {ang(dm, dc):.2f}°")
print(f"  P0 与 台帽 夹角 {ang(dp, dc):.2f}°   长度差 {abs(Lp-Lc):.3f} m")

print("=== M1 与跨中 ===")
nodes = g["modelList"][0]["bridgeModel"]["beamGJGroup"][0]["nodesInGJ"]
xs = {n.get("specialName"): n["beginDist"] for n in nodes if n.get("specialName")}
print("  梁体中点", round((xs['L']+xs['R'])/2, 4), "支点中点", round((xs['D1']+xs['D2'])/2, 4), "M1", round(xs['M1'], 4),
      "M1-D1", round(xs['M1']-xs['D1'], 4), "D2-M1", round(xs['D2']-xs['M1'], 4))

print("=== N1 的 8 个 m_layouts ===")
for grp in g["modelList"][0]["tendons"]:
    for t in grp.get("m_tendonList", []):
        if t["m_name"].startswith("N1"):
            for j, lay in enumerate(t["m_layouts"]):
                print(f"  [{j}] {json.dumps(lay, ensure_ascii=False)}")
print("=== 全部钢束线形与束数 ===")
tot = 0
for grp in g["modelList"][0]["tendons"]:
    for key in ("m_tendonList", "m_verticalTendonList"):
        for t in grp.get(key, []):
            n = len(t.get("m_layouts", []))
            tot += n
            names = {l.get("m_name") for l in t.get("m_layouts", [])}
            print(f"  {t['m_name']:<14} layouts={n} 不同名={len(names)}")
print("  合计", tot)
