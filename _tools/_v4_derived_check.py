# -*- coding: utf-8 -*-
"""把"输入参数 vs 派生分析量"的回查从 1 份 JSON 扩到全部 6 份，并补上
modelRelations 层的运行时派生名（左幅_0 / P0 / 单车道荷载 / 现浇 ...）。

复用 bdn_v4_probe.py 的 collect_probes / iter_blobs / count_in，不重复实现。
只读；不写任何文件到源工程目录。
用法: python _v4_derived_check.py <xxx.bdn> <构件计算目录>
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdn_v4_probe as P  # noqa: E402


def relation_probes(jpath):
    """modelRelations / modelList 层面的运行时派生命名。"""
    with open(jpath, encoding="utf-8-sig") as fh:
        d = json.load(fh)
    out = []
    for m in d.get("modelList", []):
        nm = m.get("name")
        if isinstance(nm, str) and nm.strip():
            out.append(("模型名", nm))
    for r in d.get("modelRelations", []):
        if not isinstance(r, dict):
            continue
        for k, lab in (("mainModel", "关系-主模型"), ("slaveModel", "关系-从模型"),
                       ("slaveGJ", "关系-从属构件"), ("mainQiche", "关系-汽车荷载"),
                       ("mainRenqun", "关系-人群荷载"), ("stageName", "关系-施工阶段")):
            v = r.get(k)
            if isinstance(v, str) and v.strip():
                out.append((lab, v))
        for k, lab in (("supportNames", "关系-支座名"), ("bidgeWidths", "关系-桥幅宽")):
            for v in (r.get(k) or [])[:6]:
                if isinstance(v, str) and v.strip():
                    out.append((lab, v))
    seen, res = set(), []
    for lab, v in out:
        if (lab, v) not in seen:
            seen.add((lab, v))
            res.append((lab, v))
    return res


def main():
    src = sys.argv[1]
    base = sys.argv[2]
    blobs = list(P.iter_blobs(src))
    print("=== BDN 数据块：%d 个 / %.2f MB ===" % (len(blobs), sum(len(b) for _, b in blobs) / 1048576.0))

    files = []
    for root, _d, names in os.walk(base):
        for n in names:
            if n.lower().endswith(".json"):
                files.append(os.path.join(root, n))
    files.sort()

    agg = {}
    for f in files:
        rel = os.path.relpath(f, base)
        inp, der, stats = P.collect_probes(f)
        rel_p = relation_probes(f)
        print("\n########## %s" % rel)
        print("  模型名=%r  nodesInGJ=%s" % (
            stats.get("model_names"),
            [stats[k] for k in sorted(stats) if k.endswith("nodesInGJ")]))
        for title, probes in (("输入参数", inp), ("派生分析量", der), ("关系层派生名", rel_p)):
            rows = []
            for lab, v in probes:
                total, _where = P.count_in(blobs, v)
                rows.append((lab, v, total))
            hit = sum(1 for _l, _v, t in rows if t > 0)
            print("  --- %s：%d 项，BDN 命中 %d 项 ---" % (title, len(rows), hit))
            for lab, v, total in rows:
                flag = "HIT " if total > 0 else "0   "
                print("    %s %-14s %-26s %d" % (flag, lab, v[:26], total))
                agg.setdefault(title, []).append((rel, lab, v, total))

    print("\n\n================ 汇总（跨 6 份 JSON 去重） ================")
    for title, rows in agg.items():
        uniq = {}
        for _rel, lab, v, total in rows:
            uniq[(lab, v)] = total
        hit = [k for k, t in uniq.items() if t > 0]
        miss = [k for k, t in uniq.items() if t == 0]
        print("\n[%s] 去重 %d 项：命中 %d / 未命中 %d" % (title, len(uniq), len(hit), len(miss)))
        if title != "输入参数":
            for lab, v in sorted(miss):
                print("    0   %-14s %s" % (lab, v))
        else:
            for lab, v in sorted(hit):
                print("    HIT %-14s %-26s %d" % (lab, v[:26], uniq[(lab, v)]))


if __name__ == "__main__":
    main()
