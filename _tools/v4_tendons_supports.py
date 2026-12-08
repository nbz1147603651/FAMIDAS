# -*- coding: utf-8 -*-
"""核实：钢束 m_layouts 是否展开为逐束；支座记录的完整结构；平弯线定义。

只读；输出写到 output/v4_structure/。
"""
import json
import os

ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
OUT = r"D:\VScode_mac\FAMIDAS\output\v4_structure"
PATH = os.path.join(ROOT, r"左幅\2 静力计算\等高通用箱梁1.json")


def main():
    with open(PATH, "rb") as fh:
        data = json.load(fh)
    L = []
    for mi, sm in enumerate(data["modelList"]):
        L.append(f"########## model[{mi}] {sm.get('name')!r}")
        # 钢束
        for g in sm.get("tendons", []):
            L.append(f" tendon group {g.get('m_name')!r}: m_pwList={len(g.get('m_pwList', []))}")
            for pw in g.get("m_pwList", []):
                L.append("   pw " + json.dumps(pw, ensure_ascii=False)[:900])
            total = 0
            for key in ("m_tendonList", "m_verticalTendonList"):
                for t in g.get(key, []):
                    lay = t.get("m_layouts", [])
                    total += len(lay)
                    L.append(f"   {key} {t.get('m_name')!r} steelType={t.get('m_steelType')!r} "
                             f"tensile={t.get('m_tensileType')!r} layouts={len(lay)} points={len(t.get('m_points', []))}")
                    for j, item in enumerate(lay):
                        L.append(f"      layout[{j}] {json.dumps(item, ensure_ascii=False)}")
            L.append(f"   => 逐束总数 = {total}")
        # 支座：完整打印一条
        for si, st in enumerate(sm.get("constructionList", [])):
            arr = st.get("m_data_boundary_support") or []
            if arr and si == 0:
                L.append(f" stage[{si}] {st.get('name')!r} boundary_support={len(arr)}")
                L.append("   完整记录[0] = " + json.dumps(arr[0], ensure_ascii=False))
                L.append("   完整记录[1] = " + json.dumps(arr[1], ensure_ascii=False))
                for j, b in enumerate(arr):
                    node = b.get("node")
                    L.append(f"   [{j}] name={b.get('name')!r} supportType={b.get('supportType')!r} "
                             f"seat={b.get('seat')!r} node={json.dumps(node, ensure_ascii=False)} "
                             f"keys={sorted(b.keys())}")
        # 截面里的预应力/扭转验算参数
        for k, s in enumerate(sm.get("sectionList", [])):
            L.append(f" section[{k}] strTitle={s.get('strTitle')!r} keys={sorted(s.keys())}")
            trc = s.get("torsionResistanceCheck")
            if trc:
                L.append("   torsionResistanceCheck = " + json.dumps(trc, ensure_ascii=False)[:1200])
            base = s.get("baseData")
            if base:
                L.append("   baseData = " + json.dumps(base, ensure_ascii=False)[:800])
    txt = os.path.join(OUT, "等高通用箱梁1.tendons_supports.txt")
    with open(txt, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print("wrote", txt, "lines=", len(L))


if __name__ == "__main__":
    main()
