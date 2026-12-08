# -*- coding: utf-8 -*-
"""核对箱梁 V4 模型里到底有哪些作用、支座、温度、预应力参数（判断"是否足以计算"）。

只读；输出写到 output/v4_structure/。
"""
import json
import os

ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
OUT = r"D:\VScode_mac\FAMIDAS\output\v4_structure"
PATH = os.path.join(ROOT, r"左幅\2 静力计算\等高通用箱梁1.json")


def brief(v, n=600):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "…"


def main():
    with open(PATH, "rb") as fh:
        data = json.load(fh)
    L = [f"===== {PATH} ====="]
    L.append(f"modelList={len(data['modelList'])}  modelRelations={len(data.get('modelRelations', []))}")
    for rel in data.get("modelRelations", []):
        L.append("  relation: " + brief(rel, 900))
    for mi, sm in enumerate(data["modelList"]):
        L.append(f"\n########## model[{mi}] name={sm.get('name')!r}")
        gi = sm.get("generalInfo", {})
        L.append("--- generalInfo ---")
        for k in sorted(gi):
            L.append(f"   {k} = {brief(gi[k], 200)}")
        op = sm.get("operation", {})
        L.append("--- operation keys ---")
        for k in sorted(op):
            v = op[k]
            if isinstance(v, list):
                L.append(f"   {k}: list[{len(v)}]")
                for j, item in enumerate(v[:4]):
                    L.append(f"      [{j}] {brief(item, 700)}")
            else:
                L.append(f"   {k} = {brief(v, 500)}")
        L.append("--- stages ---")
        for si, st in enumerate(sm.get("constructionList", [])):
            acts = {k: len(v) for k, v in st.items() if isinstance(v, list) and v}
            L.append(f"   [{si}] {st.get('name')!r} dayCount={st.get('dayCount')} "
                     f"tempUp={st.get('tempUp')} tempDown={st.get('tempDown')} tempAverage={st.get('tempAverage')}")
            L.append(f"        actions={acts}")
            for key in ("m_data_boundary_support", "m_data_linear_load", "m_data_concentrated_load",
                        "m_data_tendon_install_uninstall", "m_data_gradient_temperature",
                        "m_data_elastic_connection", "m_data_master_slave_constraint"):
                arr = st.get(key) or []
                for j, item in enumerate(arr):
                    L.append(f"        {key}[{j}] {brief(item, 700)}")
        L.append("--- 钢束 ---")
        for g in sm.get("tendons", []):
            L.append(f"   group m_name={g.get('m_name')!r} keys={sorted(g.keys())}")
            for m in g.get("m_tendonMaterialList", []):
                L.append(f"     material {brief(m, 400)}")
            for key in ("m_tendonList", "m_verticalTendonList"):
                for t in g.get(key, []):
                    L.append(f"     {key} name={t.get('m_name')!r} keys={sorted(t.keys())}")
                    L.append(f"        {brief({k: v for k, v in t.items() if k not in ('m_points', 'm_layouts')}, 800)}")
                    L.append(f"        points={brief(t.get('m_points'), 500)}")
                    L.append(f"        layouts={brief(t.get('m_layouts'), 500)}")
        L.append("--- 钢筋组 ---")
        for g in sm.get("steelbars", []):
            L.append(f"   m_name={g.get('m_name')!r} keys={sorted(g.keys())}")
    txt = os.path.join(OUT, "等高通用箱梁1.loads.txt")
    with open(txt, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print("wrote", txt, "lines=", len(L))


if __name__ == "__main__":
    main()
