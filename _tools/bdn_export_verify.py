# -*- coding: utf-8 -*-
"""GUI 导出路线的核对工具：把 BDN 索引器的"应导出清单"与磁盘上实际导出的
桥博 V4 JSON 逐项比对。

两种模式：
  checklist  只生成应导出清单（不碰磁盘导出目录）
  verify     扫描 构件计算 目录，输出 缺失 / 多余 / 解析失败 / 内容体检 报告

只读源工程；所有产物写到 --out（默认脚本上级 _poc_work）。

用法:
  python bdn_export_verify.py checklist --index <bdn_index.json> [--out DIR]
  python bdn_export_verify.py verify    --index <bdn_index.json> --calc <构件计算目录> [--out DIR]
"""
import argparse
import json
import os
import sys
import time

UPPER_PART = "上部结构"


def load_index(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build_manifest(idx):
    """返回 {side: {'components': [ {...} ], 'upper': n, 'lower': n}}，顺序按索引器。"""
    sides = {}
    for s in idx.get("sides", []):
        sides[s["name"]] = {"oid": s.get("oid"), "components": [], "upper": 0, "lower": 0}
    for c in idx.get("components", []):
        side = c.get("side")
        if side not in sides:
            sides[side] = {"oid": None, "components": [], "upper": 0, "lower": 0}
        rec = {
            "name": c["name"],
            "oid": c.get("oid"),
            "cls": c.get("cls"),
            "part": c.get("part"),
            "type": c.get("type"),
            "kind": c.get("kind"),
            "is_upper": c.get("part") == UPPER_PART,
        }
        sides[side]["components"].append(rec)
        if rec["is_upper"]:
            sides[side]["upper"] += 1
        else:
            sides[side]["lower"] += 1
    return sides


def expected_names(rec):
    """20260901 实证：上部 -> <名>.json；下部 -> <名>-静力计算模型.json。"""
    if rec["is_upper"]:
        return [rec["name"] + ".json"]
    return [rec["name"] + ".json", rec["name"] + "-静力计算模型.json"]


def match_file(basename, name):
    """精确匹配，避免 等高通用箱梁1 误配 等高通用箱梁10。"""
    if not basename.lower().endswith(".json"):
        return False
    stem = basename[:-5]
    return stem == name or stem.startswith(name + "-")


def inspect_json(path):
    """返回 (ok, info)。info 含 models / nodes / 顶层 name / 错误。"""
    info = {"size": os.path.getsize(path), "models": 0, "nodes": 0,
            "top_name": None, "has_bridge_model": False, "err": None}
    try:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        info["err"] = "JSON 解析失败: %s" % exc
        return False, info
    if not isinstance(d, dict):
        info["err"] = "顶层不是对象"
        return False, info
    info["top_name"] = d.get("name")
    ml = d.get("modelList")
    if not isinstance(ml, list) or not ml:
        info["err"] = "modelList 为空或缺失"
        return False, info
    info["models"] = len(ml)
    for m in ml:
        if isinstance(m, dict) and isinstance(m.get("bridgeModel"), dict):
            info["has_bridge_model"] = True
            bm = m["bridgeModel"]
            for g in (bm.get("beamGJGroup") or []):
                if isinstance(g, dict):
                    info["nodes"] += len(g.get("nodesInGJ") or [])
    if not info["has_bridge_model"]:
        info["err"] = "modelList 内无 bridgeModel"
        return False, info
    return True, info


def write_checklist(idx, sides, outdir):
    lines = []
    lines.append("# 桥博 V4 导出核对清单")
    lines.append("")
    lines.append("- 源工程：`%s`" % idx.get("source"))
    lines.append("- 桥 %d 座 / 桥幅 %d 个 / 构件 %d 个（上部 %d + 下部 %d）" % (
        len(idx.get("bridges", [])), len(sides),
        sum(len(v["components"]) for v in sides.values()),
        sum(v["upper"] for v in sides.values()),
        sum(v["lower"] for v in sides.values())))
    lines.append("- 生成时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    lines.append("")
    lines.append("## 操作方式（帮助文档实证）")
    lines.append("")
    lines.append("项目管理树 → 右键单击构件 → **生成桥博V4静力计算模型**。同一菜单另有")
    lines.append("「生成桥博V4墩台水平力分配模型」「生成桥博V4抗震计算模型」。")
    lines.append("")
    lines.append("输出位置：`项目文件夹/构件计算/<桥幅名>/2 静力计算/`。")
    lines.append("")
    lines.append("## 注意")
    lines.append("")
    lines.append("- 桥幅名除 `M2单幅` 已由界面确认外，其余为索引器按桥梁表 `单幅#` 推断（桥名+“单幅”），首次导出后以磁盘实际目录名为准。")
    lines.append("- 下部结构导出前提：已运行桥表、下构计算表已填（auto 亦可）。只导静力模型时，水平力相关项若为 auto 需先做水平力分配计算，否则模型内取不到水平力。")
    lines.append("- 构件名全局唯一，可直接按名字核对。")
    lines.append("")
    for side in sorted(sides, key=lambda x: (len(x), x)):
        v = sides[side]
        lines.append("## %s（上部 %d / 下部 %d）" % (side, v["upper"], v["lower"]))
        lines.append("")
        lines.append("| # | 构件名 | 部位 | 类型 | 类 | 预期 JSON |")
        lines.append("|---|---|---|---|---|---|")
        for i, rec in enumerate(v["components"], 1):
            lines.append("| %d | %s | %s | %s | %s | %s |" % (
                i, rec["name"], rec["part"], rec["type"], rec["cls"],
                " / ".join(expected_names(rec))))
        lines.append("")
    path = os.path.join(outdir, "导出核对清单.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return path


def verify(idx, sides, calc_root, outdir):
    report = {"calc_root": calc_root, "sides": {}, "summary": {}}
    md = []
    md.append("# 桥博 V4 导出核对报告")
    md.append("")
    md.append("- 源工程：`%s`" % idx.get("source"))
    md.append("- 构件计算目录：`%s`" % calc_root)
    md.append("- 时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    md.append("")

    if not os.path.isdir(calc_root):
        md.append("**目录不存在**：`%s`" % calc_root)
        path = os.path.join(outdir, "导出核对报告.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(md))
        return path, report

    actual_sides = sorted(
        d for d in os.listdir(calc_root)
        if os.path.isdir(os.path.join(calc_root, d)))
    md.append("## 桥幅目录比对")
    md.append("")
    md.append("- 清单桥幅：%s" % ", ".join(sorted(sides)))
    md.append("- 磁盘桥幅：%s" % (", ".join(actual_sides) or "（无）"))
    extra_sides = [s for s in actual_sides if s not in sides]
    missing_sides = [s for s in sides if s not in actual_sides]
    if missing_sides:
        md.append("- 清单有、磁盘无：%s" % ", ".join(sorted(missing_sides)))
    if extra_sides:
        md.append("- 磁盘有、清单无：%s" % ", ".join(extra_sides))
    md.append("")

    tot_missing, tot_ok, tot_bad, tot_extra = 0, 0, 0, 0
    for side in sorted(sides, key=lambda x: (len(x), x)):
        v = sides[side]
        sdir = os.path.join(calc_root, side)
        sub = sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []
        target = os.path.join(sdir, "2 静力计算")
        files = []
        if os.path.isdir(target):
            files = sorted(f for f in os.listdir(target) if f.lower().endswith(".json"))
        srep = {"expected": len(v["components"]), "subdirs": sub,
                "found": [], "missing": [], "bad": [], "extra": []}
        used = set()
        for rec in v["components"]:
            hit = None
            for f in files:
                if f in used:
                    continue
                if match_file(f, rec["name"]):
                    hit = f
                    break
            if hit is None:
                srep["missing"].append(rec["name"])
                continue
            used.add(hit)
            ok, info = inspect_json(os.path.join(target, hit))
            entry = {"component": rec["name"], "file": hit, **info}
            if ok:
                srep["found"].append(entry)
            else:
                srep["bad"].append(entry)
        srep["extra"] = [f for f in files if f not in used]
        report["sides"][side] = srep
        tot_missing += len(srep["missing"])
        tot_ok += len(srep["found"])
        tot_bad += len(srep["bad"])
        tot_extra += len(srep["extra"])

        md.append("## %s — 应 %d / 已导出 %d / 缺失 %d / 异常 %d / 多余 %d" % (
            side, len(v["components"]), len(srep["found"]),
            len(srep["missing"]), len(srep["bad"]), len(srep["extra"])))
        md.append("")
        if sub:
            md.append("- 桥幅下子目录：%s" % ", ".join(sub))
        if srep["found"]:
            md.append("")
            md.append("| 构件 | 文件 | 大小 | 模型数 | 节点数 | 顶层 name |")
            md.append("|---|---|---|---|---|---|")
            for e in srep["found"]:
                md.append("| %s | %s | %s | %d | %d | %s |" % (
                    e["component"], e["file"], format(e["size"], ","),
                    e["models"], e["nodes"], e["top_name"]))
        if srep["bad"]:
            md.append("")
            md.append("**异常文件**")
            for e in srep["bad"]:
                md.append("- `%s`（%s 字节）：%s" % (e["file"], format(e["size"], ","), e["err"]))
        if srep["missing"]:
            md.append("")
            md.append("**未导出**")
            for n in srep["missing"]:
                md.append("- %s" % n)
        if srep["extra"]:
            md.append("")
            md.append("**多余文件（清单里没有对应构件）**")
            for f in srep["extra"]:
                md.append("- %s" % f)
        md.append("")

    report["summary"] = {"expected": sum(len(v["components"]) for v in sides.values()),
                         "ok": tot_ok, "bad": tot_bad, "missing": tot_missing,
                         "extra": tot_extra,
                         "sides_missing": missing_sides, "sides_extra": extra_sides}
    md.insert(4, "**汇总：应导出 %d / 正常 %d / 异常 %d / 缺失 %d / 多余 %d**" % (
        report["summary"]["expected"], tot_ok, tot_bad, tot_missing, tot_extra))
    md.insert(5, "")

    path = os.path.join(outdir, "导出核对报告.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))
    with open(os.path.join(outdir, "导出核对报告.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    return path, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["checklist", "verify"])
    ap.add_argument("--index", required=True)
    ap.add_argument("--calc", default=None)
    ap.add_argument("--out", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_poc_work"))
    args = ap.parse_args()

    idx = load_index(args.index)
    sides = build_manifest(idx)
    os.makedirs(args.out, exist_ok=True)

    if args.mode == "checklist":
        p = write_checklist(idx, sides, args.out)
        print("清单 ->", p)
        print("桥幅 %d / 构件 %d（上部 %d + 下部 %d）" % (
            len(sides), sum(len(v["components"]) for v in sides.values()),
            sum(v["upper"] for v in sides.values()),
            sum(v["lower"] for v in sides.values())))
        return

    if not args.calc:
        print("verify 模式需要 --calc <构件计算目录>", file=sys.stderr)
        sys.exit(2)
    p, rep = verify(idx, sides, args.calc, args.out)
    print("报告 ->", p)
    print(json.dumps(rep["summary"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
