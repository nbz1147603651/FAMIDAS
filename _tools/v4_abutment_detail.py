# -*- coding: utf-8 -*-
"""细看桥台 V4 模型：节点、刚性臂、主从约束、荷载、基础、土层到底怎么组织。

只读；输出写到 output/v4_structure/。
"""
import json
import os

ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
OUT = r"D:\VScode_mac\FAMIDAS\output\v4_structure"

FILES = [
    r"左幅\2 静力计算\薄壁桥台1-静力计算模型.json",
    r"左幅\2 静力计算\桩柱式桥台2-静力计算模型.json",
    r"右幅\2 静力计算\薄壁桥台3-静力计算模型.json",
    r"右幅\2 静力计算\桩柱式桥台4-静力计算模型.json",
]


def brief(v, n=120):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "..."


def scan_keys(obj, prefix="", acc=None):
    acc = acc if acc is not None else set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else k
            acc.add(p)
            scan_keys(v, p, acc)
    elif isinstance(obj, list):
        for it in obj[:5]:
            scan_keys(it, prefix + "[]", acc)
    return acc


def main():
    os.makedirs(OUT, exist_ok=True)
    for rel in FILES:
        path = os.path.join(ROOT, rel)
        with open(path, "rb") as fh:
            data = json.load(fh)
        L = []
        L.append(f"===== {rel} =====")
        ml = data["modelList"]
        L.append(f"modelList={len(ml)}  modelRelations={len(data.get('modelRelations', []))}")
        for mi, model in enumerate(ml):
            L.append(f"\n--- model[{mi}] keys: {sorted(model.keys())}")
            bm = model.get("bridgeModel", {})
            L.append(f"  bridgeModel keys: {sorted(bm.keys())}")
            groups = bm.get("beamGJGroup", [])
            L.append(f"  beamGJGroup={len(groups)}")
            for gi, g in enumerate(groups):
                nodes = g.get("nodesInGJ", [])
                L.append(f"   [{gi}] keys={sorted(g.keys())}")
                L.append(f"       nodesInGJ={len(nodes)}")
                if nodes:
                    L.append(f"       node[0]={brief(nodes[0], 400)}")
                bi = g.get("beamInfo", {})
                L.append(f"       beamInfo={brief(bi, 600)}")
            ra = bm.get("rigidArmGroup", [])
            L.append(f"  rigidArmGroup={len(ra)}")
            for i, r in enumerate(ra):
                L.append(f"   [{i}] {brief(r, 500)}")
            L.append(f"  founds={len(bm.get('founds', []))}")
            for i, f in enumerate(bm.get("founds", [])):
                L.append(f"   [{i}] keys={sorted(f.keys())}")
                for k in ("pileCapFoundation", "pileFoundation", "wag", "foundationCenter"):
                    if k in f:
                        L.append(f"       {k}={brief(f[k], 700)}")
            cl = bm.get("controlLines", [])
            L.append(f"  controlLines={len(cl)}")
            for i, c in enumerate(cl):
                L.append(f"   [{i}] {brief(c, 300)}")
            # 施工阶段里的连接与荷载
            for si, st in enumerate(model.get("constructionList", [])):
                L.append(f"  stage[{si}] name={st.get('name') or st.get('stageName')!r} keys={sorted(st.keys())}")
                for key in (
                    "m_data_master_slave_constraint",
                    "m_data_elastic_connection",
                    "m_data_boundary_support",
                    "m_data_concentrated_load",
                    "m_data_linear_load",
                    "m_data_component_install_uninstall",
                    "m_data_freedom_release",
                ):
                    arr = st.get(key)
                    if isinstance(arr, list) and arr:
                        L.append(f"     {key}={len(arr)}")
                        for j, item in enumerate(arr[:6]):
                            L.append(f"       [{j}] {brief(item, 400)}")
            # 顶层其他表
            for key in ("generalInfo", "operation", "pierInfo", "geologyInfo", "drillHoleInfo",
                        "knockList", "materialDefine", "reportdata", "calcInfo"):
                if key in model:
                    v = model[key]
                    L.append(f"  {key} = {brief(v, 900)}")
            L.append(f"  sectionList={len(model.get('sectionList', []))}")
            for i, s in enumerate(model.get("sectionList", [])):
                L.append(f"   [{i}] keys={sorted(s.keys())}")
                L.append(f"       name={s.get('name') or s.get('sectName')!r} type={s.get('type') or s.get('sectType')!r}")
            L.append(f"  steelbars={len(model.get('steelbars', []))} tendons={len(model.get('tendons', []))}")
        keys = scan_keys(data)
        L.append("\n--- 含 GJ/unit/elem/bar/arm/node 字样的键 ---")
        for k in sorted(keys):
            low = k.lower()
            if any(t in low for t in ("gj", "unit", "elem", "arm", "node", "constraint", "connect", "spring", "support")):
                L.append("   " + k)
        txt = os.path.join(OUT, os.path.basename(path).replace(".json", "") + ".detail.txt")
        with open(txt, "w", encoding="utf-8") as fh:
            fh.write("\n".join(L))
        print("wrote", txt, "lines=", len(L))


if __name__ == "__main__":
    main()
