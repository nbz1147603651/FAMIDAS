# -*- coding: utf-8 -*-
"""对比：主梁文件内嵌的 P0/P1 子模型 vs 独立桥台文件；并定位桥台控制线不满足读取约定的具体字段。

只读；输出写到 output/v4_structure/。
"""
import json
import os

ROOT = r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"
OUT = r"D:\VScode_mac\FAMIDAS\output\v4_structure"
GIRDER = os.path.join(ROOT, r"左幅\2 静力计算\等高通用箱梁1.json")
ABUT = os.path.join(ROOT, r"左幅\2 静力计算\薄壁桥台1-静力计算模型.json")


def dump_model(sm, L, tag):
    L.append(f"\n=== {tag} : name={sm.get('name')!r} calcCode={sm.get('generalInfo',{}).get('m_calcCode')!r} "
             f"modeType={sm.get('generalInfo',{}).get('m_modeType')!r}")
    bm = sm.get("bridgeModel", {})
    L.append(f"  controlLines={len(bm.get('controlLines', []))} rigidArm={len(bm.get('rigidArmGroup', []))} "
             f"founds={len(bm.get('founds', []))}")
    for g in bm.get("beamGJGroup", []):
        bi = g.get("beamInfo", {})
        lc = g.get("lcInformation", {})
        L.append(f"   构件 {bi.get('name')!r} 模板={bi.get('GJTemplate')!r} checkType={bi.get('checkType')!r} "
                 f"bvertGj={bi.get('bvertGj')} beta={bi.get('beta')} nodes={len(g.get('nodesInGJ', []))}")
        L.append(f"        lcInformation={json.dumps(lc, ensure_ascii=False)[:300]}")
    for line in bm.get("controlLines", []):
        pl = line.get("pl2D", {})
        L.append(f"   控制线 {line.get('name')!r} type={line.get('type')!r} lengthDir={line.get('lengthDir')!r} "
                 f"length={line.get('length')} pl2D.keys={sorted(pl.keys())}")
        L.append(f"        workPlane={pl.get('workPlane')!r} origin={json.dumps(pl.get('origin'), ensure_ascii=False)}")
        L.append(f"        XAxis={json.dumps(pl.get('XAxis'), ensure_ascii=False)} YAxis={json.dumps(pl.get('YAxis'), ensure_ascii=False)}")
        L.append(f"        Curve={json.dumps(pl.get('Curve'), ensure_ascii=False)[:400]}")
    for st in sm.get("constructionList", []):
        acts = {k: len(v) for k, v in st.items() if isinstance(v, list) and v}
        L.append(f"   阶段 {st.get('name')!r} dayCount={st.get('dayCount')} actions={acts}")
    L.append(f"  sectionList={[s.get('strTitle') for s in sm.get('sectionList', [])]}")
    L.append(f"  steelbars={[g.get('m_name') for g in sm.get('steelbars', [])]} "
             f"tendons={[g.get('m_name') for g in sm.get('tendons', [])]}")


def main():
    L = []
    with open(GIRDER, "rb") as fh:
        g = json.load(fh)
    for i, sm in enumerate(g["modelList"]):
        dump_model(sm, L, f"主梁文件 model[{i}]")
    with open(ABUT, "rb") as fh:
        a = json.load(fh)
    for i, sm in enumerate(a["modelList"]):
        dump_model(sm, L, f"桥台文件 model[{i}]")
    txt = os.path.join(OUT, "submodel_compare.txt")
    with open(txt, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print("wrote", txt, "lines=", len(L))
    print("\n".join(L[:200]))


if __name__ == "__main__":
    main()
