# -*- coding: utf-8 -*-
"""决定性检查：BDN 里存的是"参数化设计模型"，还是也存了"桥博 V4 分析模型"。

两部分：
1) 特征串扫描：把 V4 JSON / DB4 的字段名与类型名（modelList、modelRelations、
   bridgeModel、静力计算模型 ...）拿去扫 BDN 的全部数据块（外层 ZIP 条目 + 内层 OLE 流）。
2) 取值回查：从一份已导出的 V4 JSON 里挑两类字符串回查 BDN：
   - 输入参数（材料牌号、钢束名、钢束型号、构件名、截面名、梁段名）
   - 派生分析量（桥博截面模板名、验算类型、边界条件名、支座名、桥幅级模型名）
   若"输入能查到、派生查不到"，即证明 V4 模型是运行时算出来的，不是存在文件里等读。

只读；产物 <work>/bdn_v4_probe.json
用法: python bdn_v4_probe.py <xxx.bdn> <已导出json> [输出目录]
"""
import io
import json
import os
import sys
import zipfile

import olefile

ASCII_MARKERS = [
    b"modelList", b"modelRelations", b"bridgeModel", b"constructionList",
    b"materialDefine", b"sectionList", b"tendons", b"stiffeningribs",
    b"drillHoleInfo", b"earthquakeList", b"pierInfo", b"knockList",
    b"DB4Model", b"DB4Project", b"ModelScript", b"db4projectDir",
    b"bExportEIndex", b"bExportReport", b"slaveGJ", b"fuBanPos",
]
GBK_MARKERS = ["静力计算模型", "水平力分配模型", "抗震模型", "默认计算资料"]


def iter_blobs(src):
    """产出 (标签, bytes)：外层 ZIP 每个条目；条目若是 OLE，再展开其每个 stream。"""
    z = zipfile.ZipFile(src)
    for info in z.infolist():
        data = z.read(info.filename)
        if olefile.isOleFile(io.BytesIO(data)):
            ole = olefile.OleFileIO(io.BytesIO(data))
            for e in ole.listdir(streams=True, storages=False):
                try:
                    yield ("%s!%s" % (info.filename, "/".join(e)), ole.openstream(e).read())
                except Exception as exc:  # noqa: BLE001
                    yield ("%s!%s(ERR %s)" % (info.filename, "/".join(e), exc), b"")
        else:
            yield (info.filename, data)


def first_str(d, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return None


def collect_probes(jpath):
    """返回 (输入参数 probes, 派生量 probes, 统计)。"""
    with open(jpath, encoding="utf-8") as fh:
        d = json.load(fh)
    inp, der, stats = [], [], {}
    stats["project_name"] = d.get("name")
    stats["model_names"] = [m.get("name") for m in d.get("modelList", [])]
    for mi, m in enumerate(d.get("modelList", [])):
        stats["model[%d].name" % mi] = m.get("name")
        # ---- 输入参数 ----
        md = m.get("materialDefine") or {}
        for it in (md.get("m_vecMaterialDefine") or [])[:8]:
            if isinstance(it, dict):
                v = first_str(it, ("m_strCodeName",))
                if v:
                    inp.append(("材料牌号", v))
                mi2 = it.get("m_MatInfo")
                if isinstance(mi2, dict):
                    v = first_str(mi2, ("m_MatType", "m_strName"))
                    if v:
                        inp.append(("材料类型", v))
        for td in (m.get("tendons") or [])[:2]:
            if not isinstance(td, dict):
                continue
            for t in (td.get("m_tendonList") or [])[:6]:
                if isinstance(t, dict):
                    for k, lab in (("m_name", "钢束名"), ("m_steelType", "钢束型号")):
                        v = first_str(t, (k,))
                        if v:
                            inp.append((lab, v))
            for t in (td.get("m_tendonMaterialList") or [])[:4]:
                if isinstance(t, dict):
                    v = first_str(t, ("m_MatID", "m_ID"))
                    if v:
                        inp.append(("钢束材料", v))
        for cl in (m.get("constructionList") or [])[:1]:
            if not isinstance(cl, dict):
                continue
            for it in (cl.get("m_data_component_install_uninstall") or [])[:8]:
                if isinstance(it, dict):
                    for k, lab in (("component", "构件名"), ("componentPart", "梁段名")):
                        v = first_str(it, (k,))
                        if v:
                            inp.append((lab, v))
            # ---- 派生量 ----
            for it in (cl.get("m_data_boundary_support") or [])[:8]:
                if isinstance(it, dict):
                    for k, lab in (("name", "边界条件名"), ("seat", "支座名"),
                                   ("supportType", "支座类型")):
                        v = first_str(it, (k,))
                        if v:
                            der.append((lab, v))
        # ---- 派生量：桥博侧模型属性 ----
        bm = m.get("bridgeModel") or {}
        for g in (bm.get("beamGJGroup") or [])[:4]:
            if not isinstance(g, dict):
                continue
            bi = g.get("beamInfo") or {}
            for k, lab in (("GJTemplate", "桥博截面模板"), ("checkType", "验算类型"),
                           ("referAxis", "参考坐标系")):
                v = first_str(bi, (k,))
                if v:
                    der.append((lab, v))
            v = first_str(bi, ("name",))
            if v:
                inp.append(("构件名", v))
            nodes = g.get("nodesInGJ") or []
            stats["model[%d].nodesInGJ" % mi] = len(nodes)
            for nd in nodes[:6]:
                if isinstance(nd, dict):
                    v = first_str(nd, ("Section",))
                    if v:
                        inp.append(("截面名", v))
                    v = first_str(nd, ("constraintPos",))
                    if v:
                        der.append(("节点约束位置", v))
        for k in ("sectionList", "materialDefine", "tendons", "constructionList"):
            v = m.get(k)
            stats["model[%d].%s" % (mi, k)] = len(v) if isinstance(v, (list, dict)) else None

    def dedup(lst):
        seen, out = set(), []
        for lab, v in lst:
            key = (lab, v)
            if key not in seen:
                seen.add(key)
                out.append(key)
        return out

    return dedup(inp), dedup(der), stats


def count_in(blobs, value):
    raw = value.encode("gbk", "ignore")
    if len(raw) < 2:
        return 0, []
    total, where = 0, []
    for label, data in blobs:
        n = data.count(raw)
        if n:
            total += n
            where.append((label, n))
    return total, where


def main():
    src = sys.argv[1]
    jpath = sys.argv[2] if len(sys.argv) > 2 else None
    outdir = sys.argv[3] if len(sys.argv) > 3 else os.path.dirname(os.path.abspath(src))

    blobs = list(iter_blobs(src))
    print("=== BDN 数据块：%d 个 / %.2f MB ===" % (len(blobs), sum(len(b) for _, b in blobs) / 1048576.0))

    print("=== 1) V4/DB4 特征串扫描 ===")
    marker_hits = {}
    for label, data in blobs:
        for m in ASCII_MARKERS:
            n = data.count(m)
            if n:
                marker_hits.setdefault(label, {})[m.decode("ascii")] = n
        for s in GBK_MARKERS:
            n = data.count(s.encode("gbk"))
            if n:
                marker_hits.setdefault(label, {})[s] = n
    if not marker_hits:
        print("  0 命中")
    for label in sorted(marker_hits):
        print("  %-46s %s" % (label[:46], marker_hits[label]))

    report = {"source": src, "blob_count": len(blobs),
              "blob_bytes": sum(len(b) for _, b in blobs),
              "marker_hits": marker_hits}

    if jpath:
        inp, der, stats = collect_probes(jpath)
        print("=== 2) 取值回查 ===")
        print("  工程名=%r  模型名=%r" % (stats.get("project_name"), stats.get("model_names")))
        for k in sorted(stats):
            if k.startswith("model["):
                print("   %-34s %s" % (k, stats[k]))
        for title, probes in (("输入参数（预期在 BDN 里）", inp), ("派生分析量（预期不在 BDN 里）", der)):
            print("--- %s ---" % title)
            rows = []
            for lab, v in probes:
                total, where = count_in(blobs, v)
                rows.append({"kind": lab, "value": v, "hits": total,
                             "where": where[:3]})
                print("  %-12s %-24s 命中 %-5d %s" % (lab, v[:24], total,
                                                    [w[0][:34] for w in where[:2]]))
            report[title] = rows

    out = os.path.join(outdir, "bdn_v4_probe.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("report ->", out)


if __name__ == "__main__":
    main()
