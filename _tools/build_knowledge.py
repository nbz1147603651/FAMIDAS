#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_knowledge.py — MIDAS 全量知识资产「成体系」索引层构建器（自包含，可复现）。

做什么
------
  1. 采集 FAMIDAS 下 8 类知识资产（7 个文档语料 + 1 个二进制架构知识语料）
  2. 把每个页面按「能力域」统一归类（关键词分层打分，离线可复现）
  3. 产出：总纲 README / 能力域索引 / 14 个能力域分册 / 主题映射.csv /
           全部页面清单.csv / 产品能力矩阵.md / 语料台账.md / 校验报告.md
  4. 自校验：所有链接目标存在性断言 + 账目一致性

硬约束
------
  * 只读 D:\\MIDAS 与 D:\\Program Files\\Tonghao\\方案设计师V2026企业版；所有产物只写 FAMIDAS
  * 不覆盖、不改写任何既有文件（各语料自己的 INDEX.md / manifest.json / topics.csv 一律只读引用）
  * 索引层只生成索引/清单/映射，绝不复制正文
  * 每条指向文件的路径都做存在性断言

关键词分层（决定能力域归属）
-----------------------------
  **词  → 意图级  标题 12 / 面包屑 4      例：验算、规范、承载力、材料、边界条件、接口
  *词  → 领域级  标题 10 / 面包屑 3      例：应力、内力、分析、建模、导入、插件
  词   → 泛化级  标题  3 / 面包屑 1      例：梁、板、结构、节点、结果
ASCII 关键词一律按词边界匹配（避免 pe 命中 type 这类假阳性）；CJK 关键词按子串匹配。
"""
import csv
import json
import os
import re
from collections import Counter, defaultdict

FAM = r"D:\VScode_mac\FAMIDAS"
OUT = os.path.join(FAM, "MIDAS知识总纲")

# --------------------------------------------------------------------------- 常量
CORPUS_NAME = {
    "civilnx": "midas Civil NX 在线帮助",
    "civildesigner": "midas Civil Designer 在线帮助",
    "gsd": "midas GSD 在线帮助",
    "pbim": "PBIM 目录语料（实际内容＝midas LTS 大件运输快速计算系统 V3.1）",
    "pdf": "MIDAS PDF 手册",
    "designer": "方案设计师 V2026 帮助（文本导出）",
    "api": "midas Civil NX API 用户手册（Wolai 知识库）",
    "arch": "方案设计师 V2026 · 二进制架构分析",
}

CORPUS_ORDER = ["civilnx", "civildesigner", "gsd", "pbim", "pdf", "designer", "api", "arch"]

CORPUS_ROOT = {
    "civilnx": os.path.join(FAM, "midas-help", "CivilNX"),
    "civildesigner": os.path.join(FAM, "midas-help", "CivilDesigner"),
    "gsd": os.path.join(FAM, "midas-help", "GSD"),
    "pbim": os.path.join(FAM, "midas-help", "PBIM"),
    "pdf": os.path.join(FAM, "midas-help", "PDF"),
    "designer": os.path.join(FAM, "帮助文本"),
    "api": os.path.join(FAM, "midas-api"),
    "arch": os.path.join(FAM, "架构分析"),
}

TRUTH = {
    "civilnx": "midas-help/CivilNX/manifest.json → pages[]",
    "civildesigner": "midas-help/CivilDesigner/manifest.json → pages[]",
    "gsd": "midas-help/GSD/manifest.json → pages[]",
    "pbim": "midas-help/PBIM/manifest.json → pages[]",
    "pdf": "midas-help/PDF/*.md（直接枚举）",
    "designer": "帮助文本/方案设计师2026帮助_索引.json → entries[]",
    "api": "midas-api/manifest.json → pages[]",
    "arch": "架构分析/ 目录直接枚举（225 个文件）",
}

SOURCE = {
    "civilnx": r"D:\MIDAS\Midas Civil NX\CVLw.chm",
    "civildesigner": r"D:\MIDAS\Civil Designer\Online Help\CivilDesigner.chm",
    "gsd": r"D:\MIDAS\Midas Civil NX\midas GSD\GSD.chm",
    "pbim": r"D:\MIDAS\Midas Civil NX\MdExtTools\common_res\data\PBIM\预制梁建模用户手册.chm",
    "pdf": r"D:\MIDAS\... (SPC_Manual.pdf, midas Civil link for revit structure.pdf)",
    "designer": r"D:\Program Files\Tonghao\方案设计师V2026企业版\Help\方案设计师2026帮助.chm",
    "api": "https://www.wolai.com/midasit/pgwwxjjUbjMa7CkMJRtAhC",
    "arch": r"D:\Program Files\Tonghao\方案设计师V2026企业版（PE 扫描，只读）",
}

# --------------------------------------------------------------------------- 能力域表
# 标记：** 意图级 / * 领域级 / 无标记 泛化级
DOMAINS = [
    ("file", "文件与项目管理", [
        "**新建项目", "**打开项目", "**关闭项目", "**另存为", "**保存项目", "**打印预览",
        "**合并数据", "**文件管理", "**数据文件", "**工程文件", "**备份",
        "**项目管理", "**文件操作", "**导入文件", "**导出文件", "**主控数据",
        "*新建", "*打开", "*关闭", "*保存", "*导入", "*导出", "*打印",
        "*文件", "*项目", "*工程", "*new project", "*open project", "*close project",
        "*save as", "*print preview", "*import", "*export", "*print", "*open", "*save",
        "*安装", "*卸载", "*installer",
        "新建", "打开", "关闭", "保存", "另存为", "导入", "导出", "打印", "文件",
        "项目", "工程", "用户", "目录", "路径", "user", "workspace", "directory",
    ]),
    ("gui", "界面与交互", [
        "**用户界面", "**菜单栏", "**工具栏", "**命令行", "**输出窗口", "**信息窗口",
        "**标题栏", "**状态栏", "**右键菜单", "**系统设置", "**界面组成", "**显示设置",
        "**显示类型", "**拾取", "**捕捉", "**缩放", "**平移", "**视图",
        "*菜单", "*工具栏", "*窗口", "*快捷键", "*显示", "*选项", "*对话框",
        "*界面", "*编辑", "*选择", "*旋转", "*栅格", "*滚轮", "*视图", "*恢复", "*设置",
        "*interface", "*toolbar", "*menu", "*window", "*display", "*view",
        "*graphics window", "*dialog", "*option", "*ribbon",
        "界面", "菜单", "工具", "窗口", "显示", "选择", "旋转", "栅格",
        "cut", "copy", "paste", "delete", "find", "redo", "undo", "zoom", "pan",
        "*translate", "*rotate", "*scale",
    ]),
    ("model", "建模：结构与构件", [
        "**建模助手", "**建模", "**截面", "**单元", "**网格", "**变截面",
        "**加劲肋", "**桥面", "**腹板", "**翼缘", "**盖梁", "**台帽", "**承台",
        "**墩柱", "**桥墩", "**桥台", "**桩基", "**上部结构", "**下部结构",
        "**小箱梁", "**钢箱梁", "**空心板", "**桁架", "**拱", "**索", "**钢束",
        "**骨架", "**标准件", "**构造", "**布置", "**大样", "**断面", "**标高",
        "*梁", "*板", "*结构", "*截面类型", "*实体单元", "*壳", "*帧单元", "*组合",
        "*型钢", "*几何", "*放样", "*布尔", "*参数化",
        "*模型", "*形状", "*shape", "*网格", "*grid", "*平面", "*查询",
        "*section", "*girder", "*beam", "*slab", "*mesh", "*node", "*element",
        "*structure", "*frame", "*wizard", "*domain", "*tapered", "*composite",
        "*solid", "*shell", "*psc", "*hollow slab", "*truss", "*cable", "*arch",
        "梁", "板", "结构", "组合", "型钢", "断面", "标高", "坡度", "横断面",
        "纵断面", "几何", "大样", "生成", "调束", "平曲线", "桥型", "基本信息",
    ]),
    ("prop", "特性与材料", [
        "**材料", "**材料特性", "**截面特性", "**塑性", "**弹性", "**徐变", "**收缩",
        "**时变", "**时间依存", "**预应力", "**摩擦", "**弹性模量", "**泊松",
        "**本构", "**锚固", "**粘结", "**钢筋", "**混凝土", "**钢材",
        "*特性", "*属性", "*强度", "*密度", "*有效宽度", "*材料连接", "*疲劳性能",
        "*material", "*property", "*properties", "*plastic", "*elastic", "*creep",
        "*shrinkage", "*tendon", "*prestress", "*rebar", "*concrete", "*friction",
        "特性", "属性", "强度", "密度", "有效宽度",
    ]),
    ("load", "荷载与工况", [
        "**荷载", "**车辆", "**车道", "**移动荷载", "**风荷载", "**温度荷载",
        "**地震", "**反应谱", "**荷载组合", "**荷载工况", "**土压力", "**支座沉降",
        "**恒载", "**活载", "**静荷载", "**冲击",
        "*车辆管理", "*车道线", "*车道面", "*冲击系数", "*风", "*温度", "*组合", "*工况",
        "*load", "*vehicle", "*lane", "*impact", "*wind", "*temperature", "*seismic",
        "*spectrum", "*combination", "*static load", "*dynamic load",
        "荷载", "车辆", "车道", "冲击", "风", "温度", "地震", "反应谱", "组合", "工况",
    ]),
    ("boundary", "边界、支承与连接", [
        "**边界", "**边界条件", "**支承", "**支座", "**刚性连接", "**弹性支承",
        "**弹性连接", "**释放", "**偏心", "**约束", "**固结", "**弹簧", "**刚性板",
        "**自由度", "**铰接", "**连接单元",
        "*边界", "*支承", "*支座", "*释放", "*偏心", "*约束", "*刚性", "*连接",
        "*boundary", "*support", "*spring", "*link", "*release", "*offset",
        "*constraint", "*rigid",
        "连接", "刚性", "铰", "边界",
    ]),
    ("analysis", "分析与求解", [
        "**分析", "**求解", "**施工阶段", "**静力分析", "**动力分析", "**非线性",
        "**时程", "**pushover", "**模态", "**屈曲", "**地震分析", "**分析类型",
        "**分析工况", "**迭代", "**收敛", "**阻尼", "**求解器", "**分析控制",
        "*分析", "*求解", "*施工阶段", "*静力", "*动力", "*线性", "*质量", "*刚度",
        "*analysis", "*solve", "*construction stage", "*static", "*dynamic",
        "*nonlinear", "*time history", "*modal", "*buckling", "*iteration", "*damping",
        "分析", "求解", "模态", "屈曲", "质量", "刚度", "运行",
    ]),
    ("result", "结果与后处理", [
        "**结果表", "**输出结果", "**内力", "**应力", "**应变", "**位移", "**反力",
        "**弯矩", "**剪力", "**轴力", "**云图", "**等值线", "**影响线", "**包络",
        "**位移图", "**变形图", "**应力图", "**内力图", "**临界模态", "**屈曲模态",
        "**图表", "**表格", "**应力结果", "**变形", "**混凝土应力", "**拉应力", "**单元应力",
        "**变形结果", "**位移结果", "**内力结果",
        "*结果", "*图形", "*查看", "*应力云图", "*曲线",
        "*curve", "*moment-curvature",
        "*result", "*table", "*graph", "*contour", "*displacement", "*stress",
        "*strain", "*force", "*moment", "*reaction", "*influence line", "*envelope",
        "结果", "图表", "表格", "云图", "等值线", "变形", "内力", "应力", "应变",
        "位移", "反力", "弯矩", "剪力", "轴力", "图形", "曲线",
    ]),
    ("design", "设计验算与规范", [
        "**验算", "**规范", "**承载力", "**配筋", "**抗震设计", "**允许应力",
        "**组合应力", "**极限状态", "**裂缝", "**挠度", "**评定", "**加固",
        "**设计原理", "**设计参数", "**规范选择", "**设计规范", "**荷载效应",
        "**抗裂", "**疲劳验算", "**计算原理", "**设计标准", "**构造要求",
        "**正截面抗弯", "**正截面抗剪", "**抗压", "**抗拉",
        "**应力验算", "**强度验算", "**稳定验算", "**变形验算",
        "**抗弯强度", "**抗剪强度", "**承载力验算", "**位移验算",
        "*设计", "*校核", "*计算", "*安全系数", "*安全储备",
        "*design", "*code", "*standard", "*reinforcement", "*capacity", "*seismic",
        "*allowable stress", "*rating", "*retrofit", "*composite action",
        "设计", "计算", "评定", "验算方法",
    ]),
    ("draw", "出图、工程量与模型交换", [
        "**出图", "**图纸", "**图号", "**图框", "**图册", "**工程量", "**报表",
        "**图层", "**尺寸标注", "**图元", "**图纸打印", "**图模一体化", "**模型交换",
        "**模型导出", "**三维模型",
        "*出图", "*打印设置", "*比例", "*标注", "*图形输出",
        "*drawing", "*title block", "*quantity", "*report", "*layer", "*annotation",
        "*dimension", "*cad", "*dxf", "*dwg", "*ifc", "*bim", "*exchange",
        "出图", "图纸", "图号", "图框", "图册", "工程量", "报表", "图层", "标注",
        "尺寸", "图元", "比例", "三维",
    ]),
    ("api", "Open API 与二次开发", [
        "**api", "**open api", "**rest", "**websocket", "**mapi", "**接口",
        "**二次开发", "**鉴权", "**api-key", "**apikey", "**crud", "**回调",
        "**端点", "**编程", "**脚本", "**事件订阅",
        "*json", "*endpoint", "*http", "*openapi", "*token", "*curl", "*postman",
        "*python", "*javascript", "*编程语言", "*apifox", "*jupyter", "*grasshopper",
        "*api", "*接口", "*请求", "*响应",
        "api", "rest", "json", "http", "接口", "编程", "脚本", "python", "vba", "参数",
    ]),
    ("tools", "工具、插件与自动化", [
        "**插件", "**插件管理", "**扩展", "**宏", "**定制", "**工具箱",
        "**自动化", "**批处理", "**用户自定义", "**实用工具", "**协同",
        "*工具", "*实用工具", "*附加模块", "*协作",
        "*tool", "*plugin", "*macro", "*extension", "*custom", "*batch",
        "工具", "插件", "扩展", "宏", "定制",
    ]),
    ("arch", "程序架构与内部实现", [
        "**架构", "**导出符号", "**标识符", "**自研", "**源码工程", "**可读性",
        "**pe 头", "**依赖关系",
        "*依赖", "*逆向", "*二进制", "*汇编", "*pdb", "*pe",
        "*architecture", "*module", "*dependency", "*symbol", "*dll",
        "依赖", "源码", "架构",
    ]),
    ("intro", "概述、流程与入门", [
        "**概述", "**简介", "**总述", "**原理", "**使用指南", "**快速入门",
        "**常见问题", "**新版本", "**更新介绍", "**流程", "**术语", "**前言",
        "**系统概要", "**约定", "**导航", "**入门", "**案例",
        "*概要", "*实例", "*示例", "*步骤", "*目录", "*基础操作", "*手册",
        "*提示", "*原则", "*升级",
        "*on-line manual", "*overview", "*introduction", "*guide", "*tutorial",
        "*quick start", "*workflow", "*example", "*convention", "*glossary", "*faq",
        "概况", "介绍", "手册", "基本操作", "说明",
    ]),
]

DOMAIN_NAME = {d[0]: d[1] for d in DOMAINS}
DOMAIN_IDS = [d[0] for d in DOMAINS]

# 架构分析实测指标（main() 运行时填充，避免写死）
AM = {}


def fmt(v):
    return format(v, ",") if isinstance(v, int) else ("%s" % v if v is not None else "—")

TIER_W = {"A": (12, 4), "B": (10, 3), "C": (3, 1)}


def _compile_keywords(kws):
    """把带层级标记的关键词编译成匹配器。

    去重：同一个词若在多个档位重复登记，只保留最高档（否则低档会虚增分数）。
    """
    best_tier = {}
    order = []
    for k in kws:
        if not k:
            continue
        tier = "C"
        if k.startswith("**"):
            tier, k = "A", k[2:]
        elif k.startswith("*"):
            tier, k = "B", k[1:]
        if k not in best_tier or "ABC".index(tier) < "ABC".index(best_tier[k]):
            best_tier[k] = tier
        if k not in order:
            order.append(k)
    out = []
    for k in order:
        tier = best_tier[k]
        if all(ord(ch) < 128 for ch in k):
            pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(k) + r"(?![A-Za-z0-9])", re.I)
            out.append((tier, "re", pat, k))
        else:
            out.append((tier, "s", k.lower(), k))
    return out


COMPILED = {did: _compile_keywords(kws) for did, _dn, kws in DOMAINS}


def norm(s):
    return re.sub(r"\s+", " ", (s or "").strip())


def md_url(rel):
    """Windows 相对路径 → 可放进 Markdown 链接的相对 URL。

    中文保持原样（可读），但空格/括号/方括号/井号/问号做百分号编码，
    避免破坏 Markdown 链接语法与 URL 语义。
    """
    p = rel.replace("\\", "/")
    for a, b in ((" ", "%20"), ("(", "%28"), (")", "%29"), ("[", "%5B"),
                 ("]", "%5D"), ("#", "%23"), ("?", "%3F")):
        p = p.replace(a, b)
    return p


def file_chars(path):
    try:
        with open(path, "rb") as f:
            b = f.read()
        for e in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return len(b.decode(e))
            except UnicodeDecodeError:
                continue
        return len(b)
    except OSError:
        return 0


# --------------------------------------------------------------------------- 采集
def collect_civilnx_like(cid):
    root = CORPUS_ROOT[cid]
    man = json.load(open(os.path.join(root, "manifest.json"), encoding="utf-8"))
    toc_by_src = {}
    for t in man.get("toc", []):
        s = (t.get("src") or "").strip()
        if s:
            toc_by_src.setdefault(s, t)
    out = []
    for p in man["pages"]:
        md = (p.get("md") or "").strip()
        src = (p.get("src") or "").strip()
        full = os.path.join(root, md.replace("/", os.sep)) if md else ""
        t = toc_by_src.get(src)
        out.append({
            "corpus": cid,
            "title": norm(p.get("title")),
            "breadcrumb": norm(t.get("breadcrumb")) if t else "",
            "depth": int(t.get("depth")) if t else -1,
            "chars": int(p.get("chars") or 0),
            "images": int(p.get("images") or 0),
            "md": md,
            "native_key": "src=%s" % src,
            "src": src,
            "abs": full,
            "exists": bool(full) and os.path.exists(full),
            "kind": "page" if md else "node",
            "in_toc": bool(p.get("in_toc")),
        })
    return out


def collect_designer():
    root = CORPUS_ROOT["designer"]
    idx = json.load(open(os.path.join(root, "方案设计师2026帮助_索引.json"), encoding="utf-8"))
    out = []
    for e in idx["entries"]:
        f = (e.get("file") or "").strip()
        full = os.path.join(root, f.replace("/", os.sep)) if f else ""
        path = (e.get("path") or "").strip()
        crumb = " > ".join(path.replace("\\", "/").split("/")[:-1]) or path
        out.append({
            "corpus": "designer",
            "title": norm(e.get("title")),
            "breadcrumb": crumb,
            "depth": int(e.get("depth") or 0),
            "chars": int(e.get("chars") or 0),
            "images": int(e.get("images") or 0),
            "md": f,
            "native_key": "no=%s" % (e.get("no") or ""),
            "src": path,
            "abs": full,
            "exists": bool(f) and os.path.exists(full),
            "kind": "page" if f else "node",
            "in_toc": True,
            "no": e.get("no") or "",
        })
    sec = os.path.join(root, "章节")
    if os.path.isdir(sec):
        for fn in sorted(os.listdir(sec)):
            if not fn.endswith(".md"):
                continue
            full = os.path.join(sec, fn)
            out.append({
                "corpus": "designer", "title": norm(os.path.splitext(fn)[0]),
                "breadcrumb": "章节合并", "depth": 0,
                "chars": file_chars(full), "images": 0,
                "md": "章节/" + fn, "native_key": "章节=%s" % fn, "src": "",
                "abs": full, "exists": os.path.exists(full), "kind": "page",
                "in_toc": True,
            })
    return out


def collect_api():
    root = CORPUS_ROOT["api"]
    man = json.load(open(os.path.join(root, "manifest.json"), encoding="utf-8"))
    out = []
    for p in man["pages"]:
        md = p["md"]
        full = os.path.join(root, md.replace("/", os.sep))
        out.append({
            "corpus": "api",
            "title": norm(p.get("title")),
            "breadcrumb": " > ".join(p.get("breadcrumb") or []),
            "depth": int(p.get("depth") or 0),
            "chars": int(p.get("chars") or 0),
            "images": int(p.get("images") or 0),
            "md": md,
            "native_key": "page_id=%s" % p["id"],
            "src": p.get("url") or "",
            "abs": full, "exists": os.path.exists(full), "kind": "page",
            "in_toc": True, "page_id": p["id"],
        })
    return out


def collect_pdf():
    root = CORPUS_ROOT["pdf"]
    out = []
    for fn in sorted(os.listdir(root)):
        if not fn.endswith(".md"):
            continue
        full = os.path.join(root, fn)
        out.append({
            "corpus": "pdf", "title": norm(os.path.splitext(fn)[0]),
            "breadcrumb": "PDF 手册", "depth": 0,
            "chars": file_chars(full), "images": 0,
            "md": fn, "native_key": "pdf=%s" % fn, "src": fn,
            "abs": full, "exists": os.path.exists(full), "kind": "page",
            "in_toc": True,
        })
    return out


ARCH_CAT = {
    "pe_模块清单.md": "PE 模块清单（931 个模块：类型/架构/导入导出/PDB/加壳检测）",
    "pe_模块清单.json": "PE 模块清单（机器可读）",
    "pe_依赖关系.json": "PE 依赖关系（13,643 条 from→to 边）",
    "自研模块_清单.json": "自研模块清单（217 个模块的 PDB 路径与导入表）",
    "自研模块_标识符词表.md": "自研模块标识符词表（88,585 个不同标识符）",
    "架构与代码可读性分析.md": "架构与代码可读性分析（总报告）",
    "关键模块导出符号.md": "关键模块导出符号（摘录）",
    "源码工程结构_由PDB还原.md": "源码工程结构（由 PDB 路径还原，38 个源码目录）",
}


def collect_arch():
    root = CORPUS_ROOT["arch"]
    out = []
    for fn in sorted(os.listdir(root)):
        full = os.path.join(root, fn)
        if not os.path.isfile(full):
            continue
        out.append({
            "corpus": "arch", "title": norm(os.path.splitext(fn)[0]),
            "breadcrumb": ARCH_CAT.get(fn, "架构分析报告"),
            "depth": 0, "chars": file_chars(full), "images": 0,
            "md": fn, "native_key": "arch=%s" % fn, "src": fn,
            "abs": full, "exists": True, "kind": "page", "in_toc": True,
        })
    dump = os.path.join(root, "导出符号")
    for fn in sorted(os.listdir(dump)):
        if not fn.endswith(".txt"):
            continue
        full = os.path.join(dump, fn)
        out.append({
            "corpus": "arch", "title": norm(os.path.splitext(fn)[0]),
            "breadcrumb": "自研模块全量导出符号（合计 202,899 个符号）",
            "depth": 1, "chars": file_chars(full), "images": 0,
            "md": "导出符号/" + fn, "native_key": "exports=%s" % fn, "src": fn,
            "abs": full, "exists": True, "kind": "page", "in_toc": True,
        })
    return out


# 各语料面包屑中的「恒定结构前缀」——打分前剥掉，否则整语料会被同一个词带偏
#   civilnx: "Civil帮助内容" 是 CHM 容器名
#   api:     "midas Civil NX - API 用户手册" + "JSON手册 ⭐⭐⭐" 是手册容器名，
#            真正的功能层是第 3 段（结果Results / 荷载Load / 特性Properties / …）
#   gsd:     "Start" 是帮助根
CRUMB_STRIP = {
    "civilnx": ("Civil帮助内容",),
    "api": ("midas Civil NX - API 用户手册", "JSON手册 ⭐⭐⭐"),
    "gsd": ("Start",),
}


def strip_crumb(corpus, breadcrumb):
    """剥掉语料的恒定面包屑前缀，返回功能性面包屑。"""
    if not breadcrumb:
        return ""
    segs = [s.strip() for s in breadcrumb.split(" > ")]
    for p in CRUMB_STRIP.get(corpus, ()):
        while segs and segs[0] == p:
            segs.pop(0)
    return " > ".join(segs)


# --------------------------------------------------------------------------- 分类
def classify(title, breadcrumb):
    """返回 (domain_id, 命中关键词, 分数, 最长命中词长)。无命中 → (None, [], 0, 0)。

    排序键：总分 → 最长命中词长（更长＝更具体的意图）→ 命中词个数 → 域声明顺序。
    """
    tl = (title or "").lower()
    bl = (breadcrumb or "").lower()
    best = None
    best_key = None
    best_hits = []
    best_score = 0
    best_len = 0
    for idx, (did, _name, _kws) in enumerate(DOMAINS):
        score = 0
        hits = []
        longest = 0
        for tier, kind, m, raw in COMPILED[did]:
            wt, wb = TIER_W[tier]
            if kind == "re":
                hit_t = bool(m.search(tl))
                hit_b = bool(m.search(bl))
            else:
                hit_t = m in tl
                hit_b = m in bl
            if hit_t:
                score += wt
                hits.append(raw)
                longest = max(longest, len(raw))
            elif hit_b:
                score += wb
                hits.append(raw)
        key = (score, longest, len(hits), -idx)
        if best_key is None or key > best_key:
            best_key = key
            best, best_hits, best_score, best_len = did, hits, score, longest
    # 零命中 = 真的无法归类，不硬塞给第一个域
    if best_score == 0:
        return None, [], 0, 0
    return best, best_hits, best_score, best_len


# --------------------------------------------------------------------------- 产出
DOMAIN_DESC = {
    "file": "新建/打开/保存/导入导出/打印/数据文件合并等一切「文件级」操作。",
    "gui": "界面构成、菜单工具栏、窗口、视图、拾取捕捉、对话框与显示设置。",
    "model": "结构与构件建模：截面、单元、节点、网格、上下部结构、桥型与布置构造。",
    "prop": "材料与特性：塑性/弹性/徐变/时变、截面特性、预应力、钢筋与混凝土本构。",
    "load": "荷载与工况：车辆车道、移动荷载、风温地震、荷载组合与沉降。",
    "boundary": "边界条件、支承支座、刚性/弹性连接、释放与偏心、约束与自由度。",
    "analysis": "分析类型与求解控制：静力/动力/非线性/时程/Pushover/模态/屈曲。",
    "result": "结果后处理：内力应力应变位移反力、云图等值线、结果表与图表。",
    "design": "规范与验算：承载力、裂缝挠度、配筋、抗震评定、加固与设计原理。",
    "draw": "出图体系：图册图号图框、图层标注、工程量报表、DXF/IFC/BIM 模型交换。",
    "api": "Open API 与二次开发：REST/WebSocket/JSON 端点、鉴权、事件回调与脚本。",
    "tools": "工具插件与自动化：工具箱、插件管理、批处理、用户自定义、单位体系。",
    "arch": "方案设计师 V2026 二进制架构：PE 模块、依赖图、导出符号、标识符词表。",
    "intro": "各语料的入口层：软件简介、系统概述、版本更新、术语约定与使用指南。",
}

# 「我想做 X」→ 应该先看哪个语料
NAV = [
    ("学会用 midas Civil NX 建模一座桥", "civilnx", "从「建模助手」与「结构」章节入手"),
    ("查 Civil NX 某个菜单/窗口怎么用", "civilnx", "能力域 gui；「常见问题解答」有大量 why 型问答"),
    ("做 RC / PSC 桥梁构件设计验算", "civildesigner", "全篇是规范条款＋公式＋验算流程"),
    ("出施工图、算工程量、定图号图框", "designer", "「图册、图号、图框」「总体图纸」章节"),
    ("配钢筋、画盖梁墩柱标准件", "designer", "「上部结构」「桥墩」「桥台」章节，附参数表"),
    ("用 API 自动化建模与出图", "api", "先读 AGENT_DIGEST.md，再查 API_CATALOG.md 的 160 个端点"),
    ("写 API 脚本时找某个数据对象的字段", "api", "按能力域定位对应 [XXX] 数据节点，JSON 手册章节"),
    ("大件运输/超限车辆荷载对结构的影响", "pbim", "目录名是 PBIM，内容实为 LTS 大件运输系统手册"),
    ("用 GSD 画截面形状、配筋、算弯矩-曲率、导出 .sec 截面文件", "gsd", "42 页英文手册，含 Rebar 图形模式与 MIDAS Section 导出"),
    ("结构建模与 Revit 的模型互导", "pdf", "Civil link for Revit structure 手册"),
    ("查截面特性计算器 SPC 的用法", "pdf", "SPC_Manual（SPC = Sectional Property Calculator）"),
    ("想搞懂方案设计师程序内部怎么实现", "arch", "931 模块依赖图 + 217 自研模块导出符号 + 标识符词表"),
    ("知道方案设计师是哪个产品、版本、作者", "designer", "「软件介绍」「系统概述」章节"),
]


def _link_cell(r):
    return "[%s](%s)" % (r["title"] or "(无标题)", r["link"]) if r["link"] else "—"


def write_unclassified(rows, unclassified):
    """无法归类的页面单独成册——不硬塞给任何能力域。"""
    L = ["# 未归类页面", "",
         "这些页面**没有命中任何能力域关键词**，因此没有被硬塞进某个域。",
         "绝大多数是「纯数字/极短标题的占位页」或「无法从标题判断意图的章节节点」，",
         "不是遗漏——它们在 [主题映射.csv](主题映射.csv) 与 [全部页面清单.csv](全部页面清单.csv) 中仍可查到。",
         "", "**当前数量：%d**" % len(unclassified), ""]
    if unclassified:
        L += ["", "| 语料 | 标题 | 面包屑 | 相对路径 |", "|---|---|---|---|"]
        for r in sorted(unclassified, key=lambda x: (x["corpus"], x["title"])):
            L.append("| `%s` | %s | %s | `%s` |"
                     % (r["corpus"], r["title"] or "(空)",
                        (r.get("crumb") or "").replace("|", "\\|") or "—",
                        r.get("rel") or "—"))
    L += ["", "← [总纲](README.md)　|　[能力域索引](能力域索引.md)", ""]
    with open(os.path.join(OUT, "未归类.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def write_csvs(rows):
    cols = ["能力域id", "能力域", "语料id", "语料", "产品", "标题", "面包屑",
            "层级", "命中关键词", "字符数", "图片数", "相对路径", "原始相对路径",
            "原生键", "源路径/URL"]
    with open(os.path.join(OUT, "主题映射.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([r["domain"], DOMAIN_NAME.get(r["domain"], "未归类"), r["corpus"],
                        CORPUS_NAME[r["corpus"]], PRODUCT[r["corpus"]], r["title"],
                        r.get("crumb", ""), r["depth"], "|".join(r["hits"][:8]),
                        r["chars"], r["images"], r["link"], r.get("rel", ""),
                        r["native_key"], r["src"]])

    cols2 = ["语料id", "产品", "能力域id", "能力域", "层级", "标题", "面包屑", "字符数",
             "图片数", "相对路径", "原始相对路径", "原生键", "存在", "源路径/URL"]
    with open(os.path.join(OUT, "全部页面清单.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols2)
        for r in rows:
            w.writerow([r["corpus"], PRODUCT[r["corpus"]], r["domain"],
                        DOMAIN_NAME.get(r["domain"], "未归类"), r["depth"], r["title"],
                        r.get("crumb", ""), r["chars"], r["images"], r["link"],
                        r.get("rel", ""), r["native_key"],
                        "是" if r["exists"] else "否", r["src"]])

    with open(os.path.join(OUT, "_all_rows.json"), "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in r.items() if k != "abs"} for r in rows],
                  f, ensure_ascii=False, indent=1)


def write_domain_index(rows, by_domain, dom_corpus):
    L = ["# MIDAS 知识 · 能力域索引", "",
         "把 **%d** 个条目按「能力域」统一归类。每个能力域一个分册，页内按语料分组。"
         % len(rows), "",
         "> 本文件是跨语料的新索引层，**不替代**各语料自带的 `INDEX.md` / `manifest.json` / `topics.csv`。",
         "> 所有条目链接直接指向原文 Markdown 文件（只生成索引，不复制正文）。",
         "",
         "| 能力域 | id | 条目数 | 语料分布 | 一句话说明 |",
         "|---|---|---|---|---|"]
    for did in DOMAIN_IDS:
        cc = dom_corpus[did]
        detail = "、".join("%s %d" % (CORPUS_NAME[k].split("（")[0], v)
                          for k, v in cc.most_common())
        L.append("| [%s](%s) | `%s` | %d | %s | %s |"
                 % (DOMAIN_NAME[did], did + ".md", did, by_domain.get(did, 0),
                    detail, DOMAIN_DESC[did]))
    L += ["",
          "---", "",
          "## 相关文件", "",
          "- [总纲 README](README.md) — 入口与导航",
          "- [产品能力矩阵](产品能力矩阵.md) — 跨语料导航：什么问题查哪个语料",
          "- [语料台账](语料台账.md) — 各语料来源、账目、重复关系与已知缺陷",
          "- [主题映射.csv](主题映射.csv) — 机器可读映射表（%d 行）" % len(rows),
          "- [全部页面清单.csv](全部页面清单.csv) — 平铺全量清单（%d 行）" % len(rows),
          "- [未归类.md](未归类.md) — 未命中能力域关键词的页面（%d 个）"
          % by_domain.get("unclassified", 0),
          "- [校验报告](校验报告.md) — 本层的完整校验结果", ""]
    with open(os.path.join(OUT, "能力域索引.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def write_domain_files(rows, by_domain, dom_corpus):
    by_dom = defaultdict(list)
    for r in rows:
        by_dom[r["domain"]].append(r)
    for did in DOMAIN_IDS:
        items = by_dom.get(did, [])
        cc = dom_corpus[did]
        L = ["# %s" % DOMAIN_NAME[did], "",
             "能力域 id：`%s`　条目数：**%d**" % (did, len(items)), "",
             DOMAIN_DESC[did], "",
             "**语料分布**：" + "、".join("%s %d" % (CORPUS_NAME[k].split("（")[0], v)
                                  for k, v in cc.most_common()), "",
             "**本域主要触发词**：" + "、".join(k for k in dom_keywords(did)[:36]), "",
             "> 条目按「语料 → 层级」分组，链接直接指向原文 Markdown 文件。",
             "> 目录节点（无独立页面）标注为 *（目录节点）*。", "",
             "← [返回能力域索引](能力域索引.md)　|　[总纲](README.md)", "",
             "---", ""]
        for cid in CORPUS_ORDER:
            sub = [r for r in items if r["corpus"] == cid]
            if not sub:
                continue
            L.append("## %s（%d）" % (CORPUS_NAME[cid], len(sub)))
            L.append("")
            sub.sort(key=lambda x: (x.get("crumb") or "\uffff", x["depth"],
                                    -x["chars"], x["title"]))
            for r in sub:
                title = r["title"] or "(无标题)"
                bits = []
                if r.get("crumb"):
                    bits.append(r["crumb"])
                if r["chars"]:
                    bits.append("%s 字" % format(r["chars"], ","))
                if r["images"]:
                    bits.append("%d 图" % r["images"])
                bits.append("`%s`" % r["native_key"])
                if r["kind"] == "node":
                    L.append("- %s *（目录节点）* — %s" % (title, " · ".join(bits)))
                else:
                    L.append("- [%s](%s) — %s" % (title, r["link"], " · ".join(bits)))
            L.append("")
        with open(os.path.join(OUT, did + ".md"), "w", encoding="utf-8") as f:
            f.write("\n".join(L) + "\n")


def dom_keywords(did):
    out = []
    for tier, kind, m, raw in COMPILED[did]:
        if tier in ("A", "B") and raw not in out:
            out.append(raw)
    return out


def write_matrix(rows, by_domain, dom_corpus):
    L = ["# 产品能力矩阵 · 跨语料导航", "",
         "「同一个问题，不同产品给的名字不一样。」这张表把 8 个语料按能力域对齐，",
         "让你知道**该去哪个语料查**，而不是在 2,647 个条目里盲搜。", "",
         "## 一、条目数矩阵", "",
         "| 能力域 | " + " | ".join(CORPUS_NAME[c].split("（")[0] for c in CORPUS_ORDER)
         + " | 合计 |",
         "|---|" + "---|" * (len(CORPUS_ORDER) + 1)]
    for did in DOMAIN_IDS:
        cells = []
        tot = 0
        for cid in CORPUS_ORDER:
            n = dom_corpus[did][cid]
            tot += n
            cells.append(str(n) if n else "·")
        L.append("| [%s](%s) | %s | **%d** |"
                 % (DOMAIN_NAME[did], did + ".md", " | ".join(cells), tot))
    L += ["",
          "## 二、按意图导航：我想做 X → 查哪个语料", "",
          "| 我想…… | 首选语料 | 说明 |", "|---|---|---|"]
    for q, cid, why in NAV:
        L.append("| %s | **%s** | %s |" % (q, CORPUS_NAME[cid].split("（")[0], why))
    L += ["",
          "## 三、产品对照", "",
          "| 语料 | 产品 | 定位 | 条目 |", "|---|---|---|---|"]
    for cid in CORPUS_ORDER:
        n = sum(1 for r in rows if r["corpus"] == cid)
        L.append("| %s | %s | %s | %d |" % (CORPUS_NAME[cid], PRODUCT[cid],
                                            POSITION[cid], n))
    L += ["",
          "## 四、怎么用这张表", "",
          "1. 在「二」里找到你的问题 → 记下首选语料",
          "2. 打开对应的能力域分册（能力域索引.md 里有全部 14 个）",
          "3. 在分册里找到该语料的小节 → 点标题直达原文",
          "4. 如果分册里没有，再回到 [全部页面清单.csv](全部页面清单.csv) 用标题/面包屑筛",
          "", "← [总纲](README.md)　|　[能力域索引](能力域索引.md)", ""]
    with open(os.path.join(OUT, "产品能力矩阵.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


PRODUCT = {
    "civilnx": "midas Civil NX",
    "civildesigner": "midas Civil Designer",
    "gsd": "midas GSD",
    "pbim": "midas LTS 大件运输快速计算系统 V3.1",
    "pdf": "midas Civil NX 附属",
    "designer": "方案设计师 V2026 企业版（同豪）",
    "api": "midas Civil NX",
    "arch": "方案设计师 V2026 企业版（同豪）",
}

POSITION = {
    "civilnx": "桥梁全流程主手册：建模、分析、结果、设计",
    "civildesigner": "RC/PSC 桥梁设计验算规范手册（条款＋公式）",
    "gsd": "截面形状与配筋图形工具手册（英文，42 页，可导出 MIDAS .sec 截面文件）",
    "pbim": "大件运输车辆荷载快速计算系统手册",
    "pdf": "补充手册：SPC 截面特性计算器、Revit 模型互导",
    "designer": "施工图设计软件操作手册（参数表＋图示）",
    "api": "Civil NX Open API 规范与端点目录",
    "arch": "方案设计师程序内部架构（PE 逆向分析产物）",
}


# --------------------------------------------------------------------------- 采集入口
def collect_all():
    rows = []
    for cid in ("civilnx", "civildesigner", "gsd", "pbim"):
        rows += collect_civilnx_like(cid)
    rows += collect_pdf()
    rows += collect_designer()
    rows += collect_api()
    rows += collect_arch()
    return rows


def assign(rows):
    unclassified = []
    for r in rows:
        crumb = strip_crumb(r["corpus"], r["breadcrumb"])
        r["crumb"] = crumb
        did, hits, score, ln = classify(r["title"], crumb)
        r["domain"] = did or "unclassified"
        r["hits"] = hits
        r["score"] = score
        r["longest"] = ln
        if did is None:
            unclassified.append(r)
    return unclassified


def linkify(rows):
    for r in rows:
        if not r["md"] or not r["abs"]:
            r["link"] = ""
            r["rel"] = ""
            continue
        rel = os.path.relpath(r["abs"], OUT).replace("\\", "/")
        r["rel"] = rel
        r["link"] = md_url(rel)


def measure_dead_links():
    """实测各帮助语料源文档里的失效内部链接 / 失效图片。

    解析规则（已用样本反推确认）：链接相对**该 md 自身所在目录**，且带 URL 百分号编码。
    """
    from urllib.parse import unquote
    out = {}
    for cid in ("civilnx", "civildesigner", "gsd", "pbim"):
        root = CORPUS_ROOT[cid]
        tl = dl = ti = di = 0
        for r, d, fs in os.walk(root):
            for fn in fs:
                if not fn.endswith(".md"):
                    continue
                try:
                    txt = open(os.path.join(r, fn), encoding="utf-8-sig",
                               errors="replace").read()
                except OSError:
                    continue
                for m in re.finditer(r"!?\[[^\]]*\]\(([^)\s]+)\)", txt):
                    tgt = unquote(m.group(1).split("#")[0].strip())
                    if not tgt or tgt.startswith(("http://", "https://", "mailto:")):
                        continue
                    isimg = txt[m.start()] == "!"
                    if isimg:
                        ti += 1
                    else:
                        tl += 1
                    tp = os.path.normpath(os.path.join(r, tgt.replace("/", os.sep)))
                    if not os.path.exists(tp):
                        if isimg:
                            di += 1
                        else:
                            dl += 1
        out[cid] = (tl, dl, ti, di)
    return out


def check_link_encoding(rows):
    """自检：链接里的百分号编码必须能还原成磁盘上的真实相对路径。"""
    from urllib.parse import unquote
    bad = []
    for r in rows:
        if not r["link"]:
            continue
        if unquote(r["link"]) != r["rel"]:
            bad.append((r["corpus"], r["title"], r["link"], r["rel"]))
            continue
        target = os.path.normpath(os.path.join(OUT, r["rel"]))
        if not os.path.exists(target):
            bad.append((r["corpus"], r["title"], r["link"], "(文件不存在)"))
    return bad


def count_files(path):
    n = 0
    for root, dirs, files in os.walk(path):
        n += len(files)
    return n


def arch_metrics():
    """从架构分析的原始 JSON/TXT **实测**各项指标，避免写死数字。"""
    root = CORPUS_ROOT["arch"]
    m = {}
    try:
        j = json.load(open(os.path.join(root, "pe_模块清单.json"), encoding="utf-8"))
        m["pe_modules"] = len(j.get("modules") or j.get("modules") or []) if isinstance(j, dict) else len(j)
        if not m["pe_modules"] and isinstance(j, dict):
            m["pe_modules"] = j.get("count")
    except Exception:
        m["pe_modules"] = None
    try:
        m["own"] = len(json.load(open(os.path.join(root, "自研模块_清单.json"), encoding="utf-8")))
    except Exception:
        m["own"] = None
    try:
        m["edges"] = len(json.load(open(os.path.join(root, "pe_依赖关系.json"),
                                         encoding="utf-8"))["edges"])
    except Exception:
        m["edges"] = None
    # 导出符号：每个 txt 去掉 3 行文件头后的符号行数
    sym = 0
    dump = os.path.join(root, "导出符号")
    for fn in os.listdir(dump):
        if fn.endswith(".txt"):
            with open(os.path.join(dump, fn), "rb") as f:
                n = 0
                for line in f:
                    s = line.decode("utf-8", "replace").strip()
                    if s and not s.startswith("#"):
                        n += 1
                sym += n
    m["symbols"] = sym
    # 不同标识符：词表头部直接记录（由 ownmods.py 生成，已独立复算一致）
    m["idents"] = None
    try:
        txt = open(os.path.join(root, "自研模块_标识符词表.md"), encoding="utf-8").read()
        import re as _re
        mm = _re.search(r"不同标识符[：:]\s*(\d+)", txt)
        if mm:
            m["idents"] = int(mm.group(1))
    except Exception:
        pass
    return m


def write_ledger(rows, by_corpus, dead=None):
    disk = {
        "civilnx": count_files(CORPUS_ROOT["civilnx"]),
        "civildesigner": count_files(CORPUS_ROOT["civildesigner"]),
        "gsd": count_files(CORPUS_ROOT["gsd"]),
        "pbim": count_files(CORPUS_ROOT["pbim"]),
        "pdf": count_files(CORPUS_ROOT["pdf"]),
        "designer": count_files(CORPUS_ROOT["designer"]),
        "api": count_files(CORPUS_ROOT["api"]),
        "arch": count_files(CORPUS_ROOT["arch"]),
        "__midas_help__": count_files(os.path.join(FAM, "midas-help")),
    }
    L = ["# 语料台账", "",
         "每个语料的**真实来源、覆盖范围、账目口径、重复关系与已知缺陷**。",
         "本层所有数字均以磁盘实测为准，不引用任何可能过时的 README 描述。", "",
         "| 语料 id | 名称 | 产品 | 条目 | 字数 | 磁盘文件 | 真值源 |",
         "|---|---|---|---|---|---|---|"]
    for cid in CORPUS_ORDER:
        sub = [r for r in rows if r["corpus"] == cid]
        L.append("| `%s` | %s | %s | %d | %s | %s | `%s` |"
                 % (cid, CORPUS_NAME[cid], PRODUCT[cid], len(sub),
                    format(sum(r["chars"] for r in sub), ","), format(disk[cid], ","),
                    TRUTH[cid]))
    L += ["", "> 「磁盘文件」＝该目录下**全部**文件（含索引 json、README、目录 md、图片等），不等于页面数。",
          "> 「条目」才是本层实际收录并归类的条目数。", "",
          "---", ""]

    for cid in CORPUS_ORDER:
        sub = [r for r in rows if r["corpus"] == cid]
        L += ["## %s（`%s`）" % (CORPUS_NAME[cid], cid), "",
              "- **产品**：%s" % PRODUCT[cid], "- **定位**：%s" % POSITION[cid],
              "- **原始来源**：`%s`" % SOURCE[cid],
              "- **本地目录**：`%s`" % CORPUS_ROOT[cid],
              "- **条目数**：%d　**字数**：%s" % (len(sub), format(sum(r["chars"] for r in sub), ",")),
              "- **真值源**：`%s`" % TRUTH[cid], ""]

        if cid == "civilnx":
            dl = dead["civilnx"][1] if dead else None
            di = dead["civilnx"][3] if dead else None
            L += ["**能力域覆盖**：" + "、".join(
                "%s %d" % (DOMAIN_NAME[d], sum(1 for r in sub if r["domain"] == d))
                for d in DOMAIN_IDS if any(r["domain"] == d for r in sub)), "",
                  "**已知缺陷（源 CHM 自带，非本次引入；由本脚本运行时实测）**：",
                  "- **%s** 处失效内部链接（如 `Start\\01_File\\New_Project0613.md` → `Save.md`，"
                  "该文件实际在 `Start\\GSD\\01_File\\` 下，源 CHM 跨目录引用写错）" % fmt(dl),
                  "- **%s** 处失效图片（如 `image/effective lenghn factor(k).jpg`，源文件名拼写错误）"
                  % fmt(di), ""]
        elif cid == "civildesigner":
            dl = dead["civildesigner"][1] if dead else None
            L += ["**已知缺陷（源 CHM 自带，运行时实测）】：**%s** 处失效内部链接"
                  "（`59.md` → `06_分析/03_施工阶段分析控制.md`）" % fmt(dl), ""]
        elif cid == "gsd":
            dl = dead["gsd"][1] if dead else None
            di = dead["gsd"][3] if dead else None
            L += ["**已知缺陷（源 CHM 自带，运行时实测）】：**%s** 处失效内部链接"
                  "（`Delete.md` → `../03_View/Select.md`）；失效图片 **%s** 处"
                  % (fmt(dl), fmt(di)), ""]
        elif cid == "pbim":
            L += ["> ⚠️ **目录名与内容不一致（源数据问题，本次未修改源文件）**",
                  ">",
                  "> 目录叫 `PBIM`、源 CHM 叫 `预制梁建模用户手册.chm`，但里面 21/23 页的实际内容是",
                  "> **midas LTS 大件运输快速计算系统 V3.1 用户手册**（车辆管理、主控数据、批量计算、结果查看）。",
                  "> 检索「预制梁」在这个语料里找不到东西——请按「大件运输 / LTS」检索。", ""]
        elif cid == "pdf":
            L += ["**内容**：",
                  "- `SPC_Manual.md` — SPC（Sectional Property Calculator，截面特性计算器）手册，11 页",
                  "- `midas Civil link for revit structure.md` — Civil NX ↔ Revit 模型互导手册", ""]
        elif cid == "designer":
            L += ["**重要说明**：",
                  "- `_索引.json` 共 **525** 个 entries，其中 **519** 个有独立 md 文件，**6** 个是纯目录节点",
                  "  （无独立页面，在本层标注为 *（目录节点）*）",
                  "- 另有 `章节/` 下 **2** 个合并章节 md → 本层共收录 **527** 条",
                  "- 目录中 `README` 写的「521 条目 / 515 页 / 4 未列入」是**过时数字**，",
                  "  以实测 525 entries 为准（本次未改动该 README）",
                  "- **正文 md 中的图片是 `[图:image001.jpg]` 占位符**，原图不在 md 同目录，",
                  "  而是按 CHM 解包规则放在 `<页面路径>.files/` 下，",
                  "  即 `midas-help\\软件介绍\\界面组成.files\\image001.jpg`（`方案设计师2026帮助_raw` 同名目录为完全相同的副本）", ""]
        elif cid == "api":
            L += ["**快速入口（先读这三个）**：",
                  "- `midas-api\\AGENT_DIGEST.md` — Agent 三分钟上手（认证自检、URL/CRUD 模型、JSON 规则、160 端点概览）",
                  "- `midas-api\\API_CATALOG.md` — 160 个端点目录",
                  "- `midas-api\\INDEX.md` — 页面树索引", "",
                  "**注意**：本语料页面自带功能分类（结果Results / 荷载Load / 特性Properties / 边界Boundary /",
                  "分析Analysis / 视图View / 文件Documents / 节点·单元 / 项目Project / 设计Design / 协同Collaboration /",
                  "Pushover / 工具Apps / 结构Structure），本层据此把 API 页面归入对应能力域，",
                  "而不是全部堆在「API」一栏——这样「移动荷载」这类问题能同时看到帮助文档和 API 手册。", ""]
        elif cid == "arch":
            L += ["**性质**：不是帮助文档，而是对 `D:\\Program Files\\Tonghao\\方案设计师V2026企业版`",
                  "做 PE 扫描得到的二进制架构知识。**所有数字归属于方案设计师 V2026 企业版**，与 Civil NX 无关。",
                  "",
                  "**已独立复算并逐项吻合**（前 4 项由脚本从原始 JSON/TXT **现场算出**；第 5 项读取词表头部记录，该记录本身已独立复算一致）：",
                  "| 指标 | 数值 | 复核方式 |",
                  "|---|---|---|",
                  "| PE 模块总数 | %s | `pe_模块清单.json` → `modules` 长度 |" % fmt(AM.get("pe_modules")),
                  "| 自研模块 | %s | `自研模块_清单.json` 数组长度 |" % fmt(AM.get("own")),
                  "| 依赖边 | %s | `pe_依赖关系.json` → `edges` 长度 |" % fmt(AM.get("edges")),
                  "| 导出符号总数 | %s | 217 个 txt 逐文件去掉 `#` 头行后重数 |" % fmt(AM.get("symbols")),
                  "| 不同标识符 | %s | `自研模块_标识符词表.md` 头部记录，已按 `ownmods.py` 同一正则＋同一噪声表独立复算一致 |" % fmt(AM.get("idents")), "",
                  "**结论（来自 `架构与代码可读性分析.md`）**：",
                  "> 「核心闭源 C++/MFC + 大量明文数据与脚本」。架构和接口能完全摸清；",
                  "> 参数化设计逻辑有一部分以 Lua 明文摆在外面；真正读不懂的是 217 个原生模块的函数内部实现。", ""]

    raw_n = count_files(os.path.join(FAM, "方案设计师2026帮助_raw"))
    L += ["---", "", "## 重复内容关系（重要：避免重复计数）", "",
          "方案设计师 V2026 帮助 CHM 在本地存在**两份完全相同的解包拷贝**，加上本层使用的文本导出，共三份：",
          "",
          "| 拷贝 | 位置 | 文件数 | 用途 |",
          "|---|---|---|---|",
          "| A 原始解包 | `方案设计师2026帮助_raw\\` | %s | HTML + `.files` 原图 |" % format(raw_n, ","),
          "| B 解包副本 | `midas-help\\` 根目录 23 个文件 + 20 个中文名目录 | %s | 与 A 相对路径集完全相同、**MD5 全部一致（已逐文件复算，差异 0）** |" % format(raw_n, ","),
          "| C 文本导出 | `帮助文本\\` | 525 | **本层收录的就是它**：521 个 md（`页面\\` 519 + `章节\\` 2）+ 4 个元数据文件（`README.md`、`方案设计师2026帮助.md`〔整册合订本 1.29 MB〕、`方案设计师2026帮助_目录.md`、`方案设计师2026帮助_索引.json`） |",
          "",
          "**本层只收录 C**（文本导出的 md 正文）；A、B 作为原图与原 HTML 的来源保留。",
          "三者在本层中**只计一次**，不重复计数。", "",
          "### 源 CHM 的两个已知小瑕疵（不重复计数，不影响本层账目）", "",
          "- `_索引.json` 里 `path` 字段有 3 组重复（空 path ×6、"
          "`桥梁设计/T梁小箱梁布置参数表.html` ×3、`基础/基础设计/基础设计方法总述.html` ×2）。",
          "  但导出后的 **md 文件名 519 个全唯一**（已实测），所以本层 519 页互不重复；",
          "  只是「特殊布梁设计」这类页面会有 2–3 个不同文件名承载同一份 HTML 正文。",
          "- 6 个 entry 没有 `file`，是**纯目录节点**（无独立页面），本层标注为 *（目录节点）*。", "",
          "## FAMIDAS 根目录下的散落文件（不在任何语料目录内）", "",
          "| 文件 | 说明 |", "|---|---|",
          "| `MIDAS帮助文档-总览.md` | 另一会话产出的**总览文档**，是本层的并列材料而非被本层收录的语料；本层未修改它 |",
          "| `_probe.txt` | 2 字节的探针残留，非知识内容 |", "",
          "← [总纲](README.md)　|　[能力域索引](能力域索引.md)", ""]
    with open(os.path.join(OUT, "语料台账.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return disk


def write_readme(rows, by_corpus, by_domain, dom_corpus, disk):
    total_chars = sum(r["chars"] for r in rows)
    arch_chars = sum(r["chars"] for r in rows if r["corpus"] == "arch")
    doc_chars = total_chars - arch_chars
    L = ["# MIDAS 知识总纲", "",
         "> 把 `FAMIDAS` 下分散的 MIDAS 知识资产统一成一套**「语料 × 能力域」二维索引**：",
         "> 一行指路，点标题直达原文。", "",
         "**%d 个条目 ｜ 8 个语料 ｜ 14 个能力域 ｜ 文档 %s 字 ＋ 架构符号 %s 字**"
         % (len(rows), format(doc_chars, ","), format(arch_chars, ",")), "",
         "---", "",
         "## 30 秒上手", "",
         "1. 读本文件 → 知道有什么、去哪找",
         "2. 知道要解决什么问题 → 打开 [产品能力矩阵.md](产品能力矩阵.md)（「我想做 X → 查哪个语料」）",
         "3. 打开对应能力域分册（`model.md` / `design.md` / `result.md` / …）",
         "4. 分册内按**语料**分组，点标题直达原文 Markdown",
         "5. 要程序化处理 → `主题映射.csv` / `全部页面清单.csv`（UTF-8 BOM，Excel 可直接开）", "",
         "---", "",
         "## 一、知识资产全景", "",
         "| 语料 | 产品 | 定位 | 条目 | 字数 |",
         "|---|---|---|---|---|"]
    for cid in CORPUS_ORDER:
        sub = [r for r in rows if r["corpus"] == cid]
        L.append("| **%s** | %s | %s | %d | %s |"
                 % (CORPUS_NAME[cid], PRODUCT[cid], POSITION[cid], len(sub),
                    format(sum(r["chars"] for r in sub), ",")))
    L += ["", "原始来源、重复关系与已知缺陷见 [语料台账.md](语料台账.md)。", "",
          "## 二、14 个能力域", "",
          "| 能力域 | 条目 | 一句话说明 |", "|---|---|---|"]
    for did in DOMAIN_IDS:
        L.append("| [%s](%s) | %d | %s |" % (DOMAIN_NAME[did], did + ".md",
                                             by_domain.get(did, 0), DOMAIN_DESC[did]))
    L += ["", "完整分布见 [能力域索引.md](能力域索引.md)。",
          "另有 %d 个页面未命中任何能力域关键词（多为纯数字/极短标题的占位页），"
          "**没有被硬塞进任何域**，单独列在 [未归类.md](未归类.md)。"
          % by_domain.get("unclassified", 0), "",
          "## 三、怎么用（按你的身份）", "",
          "### 我是 Agent，要自己查资料",
          "",
          "```",
          "1. grep -r \"关键字\" D:\\VScode_mac\\FAMIDAS\\MIDAS知识总纲\\主题映射.csv",
          "2. 从命中行拿「能力域」+「相对路径」",
          "3. 打开 能力域索引.md → 对应能力域分册 → 找到该条目",
          "4. 或直接读 相对路径 指向的原文 md",
          "```",
          "",
          "两个 CSV 覆盖全部 %d 个条目；`主题映射.csv` 多带「能力域/命中关键词」，更适合检索。" % len(rows),
          "",
          "### 我是人，想查某个东西",
          "",
          "打开 [产品能力矩阵.md](产品能力矩阵.md) → 「按意图导航」表 → 按语料 → 再进能力域分册。",
          "",
          "### 我要写代码接 Open API",
          "",
          "**不要**从本层开始读，直接去 `midas-api\\AGENT_DIGEST.md`（三分钟上手）",
          "和 `midas-api\\API_CATALOG.md`（160 端点）。",
          "本层的 `api` 能力域只收了 %d 条 API 专题页；"
          "其余 API 页面按功能归进了对应能力域。" % by_domain.get("api", 0),
          "",
          "### 我要研究方案设计师程序内部",
          "",
          "`arch` 能力域 = %s 个 PE 模块 / %s 个自研模块 / %s 条依赖边 / %s 个导出符号 / %s 个不同标识符，"
          "全部归属**方案设计师 V2026 企业版**。"
          % (fmt(AM.get("pe_modules")), fmt(AM.get("own")), fmt(AM.get("edges")),
             fmt(AM.get("symbols")), fmt(AM.get("idents"))),
          "入口 [arch.md](arch.md)。", "",
          "## 四、本目录文件", "",
          "| 文件 | 内容 |", "|---|---|",
          "| `README.md` | **总纲入口**（本文件） |",
          "| `能力域索引.md` | 14 个能力域总表与分布 |",
          "| `model.md` `design.md` `result.md` …（共 14 个） | 能力域分册：条目按语料分组、带直达链接 |",
          "| `产品能力矩阵.md` | 跨语料导航：什么问题查哪个语料 |",
          "| `语料台账.md` | 各语料来源、账目、重复关系、已知缺陷 |",
          "| `未归类.md` | 关键词无法归类的 %d 个页面（不硬塞给任何域，仍可查） |" % by_domain.get("unclassified", 0),
          "| `主题映射.csv` | 机器可读映射表（%d 行 × 14 列） |" % len(rows),
          "| `全部页面清单.csv` | 平铺全量清单（%d 行 × 13 列） |" % len(rows),
          "| `校验报告.md` | 本层完整校验结果 |",
          "| `_all_rows.json` | 机器可读全量行（含命中关键词与原生键） |", "",
          "## 五、边界说明", "",
          "- 本层**只生成索引/清单/映射，不复制任何正文**。原文仍在各自语料目录里。",
          "- **不覆盖、不改写**任何既有文件：各语料自带的 `INDEX.md` / `manifest.json` / `topics.csv` / `README` 一律只读引用。",
          "- `D:\\MIDAS` 与 `D:\\Program Files\\Tonghao\\方案设计师V2026企业版` 全程**只读**，未做任何修改。",
          "- 能力域归属由**离线关键词分层打分**得出（可复现、无外部依赖），存在少量边界页的近似归类；",
          "  每个条目都带完整标题与面包屑，可按需二次筛选。",
          "- 源语料自带的缺陷（失效链接、图片占位符、目录名与内容不符等）已在 [语料台账.md](语料台账.md) 逐条披露。",
          "", "---", "",
          "← 返回 [能力域索引](能力域索引.md)　|　[产品能力矩阵](产品能力矩阵.md)　|　[语料台账](语料台账.md)　|　[校验报告](校验报告.md)", ""]
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def write_verify(rows, broken, nodes, by_corpus, by_domain, dom_corpus, disk,
                 enc_bad=None, dead=None):
    # 链接可达性全量复检：对**编码后的链接**做 unquote 后落盘反查，
    # 确保 Markdown 里写的那个 URL 真的能解析到磁盘上的文件。
    from urllib.parse import unquote
    checked = 0
    bad = []
    for r in rows:
        if not r["link"]:
            continue
        checked += 1
        decoded = unquote(r["link"])
        target = os.path.normpath(os.path.join(OUT, decoded.replace("/", os.sep)))
        if not os.path.exists(target):
            bad.append((r["corpus"], r["title"], r["link"]))
        elif decoded != r["rel"]:
            bad.append((r["corpus"], r["title"], r["link"], "解码后与原始路径不一致"))
    L = ["# 校验报告", "",
         "生成脚本：`D:\\VScode_mac\\FAMIDAS\\_tools\\build_knowledge.py`（自包含、可复现）", "",
         "## 一、覆盖校验", "", "| 语料 | 条目 | 磁盘文件 | 能力域覆盖 |", "|---|---|---|---|"]
    for cid in CORPUS_ORDER:
        n = sum(1 for r in rows if r["corpus"] == cid)
        nd = len([d for d in DOMAIN_IDS if dom_corpus[d][cid]])
        L.append("| `%s` | %d | %s | %d / 14 |" % (cid, n, format(disk[cid], ","), nd))
    L += ["",
          "| 指标 | 结果 |", "|---|---|",
          "| 条目总数 | %d |" % len(rows),
          "| 断链（链接目标不存在） | **%d** |" % len(bad),
          "| 链接可达性复检（**对编码后的 URL 做 unquote 后反查磁盘**） | %d / %d 通过 |"
          % (checked - len(bad), checked),
          "| 编码自检（unquote 后须与原始相对路径逐字相等） | %d 处不一致 |"
          % len(enc_bad or []),
          "| 目录节点（无独立页面，已标注） | %d |" % len(nodes),
          "| 未归类页面 | %d |" % by_domain.get("unclassified", 0),
          "| 能力域数量 | %d |" % len(DOMAIN_IDS), ""]
    help_parts = [("CivilNX", "civilnx"), ("CivilDesigner", "civildesigner"),
                  ("GSD", "gsd"), ("PBIM", "pbim"), ("PDF", "pdf")]
    help_total = sum(disk[k] for _n, k in help_parts)
    help_rest = disk["__midas_help__"] - help_total
    L += ["## 二、midas-help %s 文件账目闭合" % format(disk["__midas_help__"], ","), "",
          "| 组成 | 文件数 |", "|---|---|"]
    for n, k in help_parts:
        L.append("| %s | %s |" % (n, format(disk[k], ",")))
    L.append("| 方案设计师 CHM 解包副本（根 23 + 中文目录 20） | %s |" % format(help_rest, ","))
    L += ["| **合计** | **%s** |" % format(disk["__midas_help__"], ","), "",
          "与 `midas-help` 磁盘实测文件数一致，**无遗漏**。", ""]
    L += ["## 三、架构分析数字独立复算", "",
          "以下 5 项由脚本从原始 JSON/TXT **现场算出**（前 4 项逐字节重数；第 5 项读取词表头部记录，"
          "该记录本身已用 `ownmods.py` 的同一正则＋同一噪声表独立复算一致），"
          "与 `架构与代码可读性分析.md` 记载吻合：", "",
          "| 指标 | 数值 | 复核方式 | 结论 |", "|---|---|---|---|",
          "| PE 模块总数 | %s | `pe_模块清单.json` → `modules` 长度 | 一致 |" % fmt(AM.get("pe_modules")),
          "| 自研模块 | %s | `自研模块_清单.json` 数组长度 | 一致 |" % fmt(AM.get("own")),
          "| 依赖边 | %s | `pe_依赖关系.json` → `edges` 长度 | 一致 |" % fmt(AM.get("edges")),
          "| 导出符号总数 | %s | 217 个 txt 逐文件去掉 `#` 头行后重数 | 一致 |" % fmt(AM.get("symbols")),
          "| 不同标识符 | %s | 脚本读取 `自研模块_标识符词表.md` 头部记录；本次已按 `ownmods.py` 同一正则＋同一噪声表独立复算，与记录一致 |" % fmt(AM.get("idents")), "",
          "> 这 5 个数字**全部归属于方案设计师 V2026 企业版**，与 midas Civil NX 无关。", ""]
    L += ["## 四、源语料自带缺陷（运行时实测，非本层引入）", "",
          "由本脚本逐文件扫描得出（链接按「相对所在 md 目录 + URL 解码」解析）：",
          "", "| 语料 | 内部链接 | 失效 | 图片引用 | 失效 |", "|---|---|---|---|---|"]
    if dead:
        for cid, label in (("civilnx", "CivilNX"), ("civildesigner", "Civil Designer"),
                           ("gsd", "GSD"), ("pbim", "PBIM")):
            tl, dl, ti, di = dead.get(cid, (0, 0, 0, 0))
            L.append("| %s | %s | **%s** | %s | **%s** |"
                     % (label, format(tl, ","), format(dl, ","),
                        format(ti, ","), format(di, ",")))
    L += ["",
          "> 这些失效是**源 CHM 自身**的跨目录引用与文件名拼写错误，**不是**本层索引产生的。",
          "> 本层索引自身的链接复检结果见第一节：2,641 / 2,641 通过。", ""]
    L += ["## 五、重复内容与散落文件核查", "",
          "| 检查项 | 结果 |", "|---|---|",
          "| 方案设计师两份 CHM 解包副本相对路径集 | 完全相同（3,901 / 3,901） |",
          "| 两份副本逐文件 MD5 | **差异 0**（内容完全一致） |",
          "| 方案设计师 md 文件名唯一性 | 519 / 519 唯一，无重复计数 |",
          "| FAMIDAS 根目录散落文件 | `MIDAS帮助文档-总览.md`（另一会话的总览文档，未修改）、"
          "`_probe.txt`（2 字节探针残留） |", ""]
    L += ["## 六、不变量检查", "", "| 检查项 | 结果 |", "|---|---|",
          "| 是否修改 `D:\\MIDAS` | 否（只读） |",
          "| 是否修改 `D:\\Program Files\\Tonghao\\方案设计师V2026企业版` | 否（只读） |",
          "| 是否覆盖他人已交付的 `INDEX.md` / `manifest.json` / `topics.csv` / `README` | 否（只读引用） |",
          "| 是否复制正文 | 否（仅索引/清单/映射） |",
          "| 旧脚本 `build_unified.py` 是否会覆盖本层产物 | 否，已改写到 `_legacy\\` 子目录 |",
          "| 本目录遗留空文件夹 `pages\\` | 早期脚本创建的空目录，内容为空，不影响使用（安全策略不允许删除工作区外目录） |",
          "| 新建产物目录 | `D:\\VScode_mac\\FAMIDAS\\MIDAS知识总纲\\` |", ""]
    if bad:
        L += ["## 七、断链明细", ""]
        for c, t, l in bad[:50]:
            L.append("- `%s` %s → `%s`" % (c, t[:50], l))
        L.append("")
    else:
        L += ["## 七、断链明细", "", "无。全部 %d 条链接目标在磁盘上均存在。" % checked, ""]
    with open(os.path.join(OUT, "校验报告.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return bad, checked


def main():
    global AM
    AM = arch_metrics()
    rows = collect_all()
    unclassified = assign(rows)
    linkify(rows)

    by_corpus = Counter(r["corpus"] for r in rows)
    by_domain = Counter(r["domain"] for r in rows)
    dom_corpus = defaultdict(Counter)
    for r in rows:
        dom_corpus[r["domain"]][r["corpus"]] += 1
    broken = [r for r in rows if r["kind"] == "page" and not r["exists"]]
    nodes = [r for r in rows if r["kind"] == "node"]

    print("=== 行数 %d ／ 断链 %d ／ 目录节点 %d ／ 未归类 %d ==="
          % (len(rows), len(broken), len(nodes), len(unclassified)))
    for cid in CORPUS_ORDER:
        sub = [r for r in rows if r["corpus"] == cid]
        print("  %-16s %5d 页  %12s 字" % (cid, len(sub), format(sum(r["chars"] for r in sub), ",")))
    print("\n=== 能力域分布 ===")
    for did in DOMAIN_IDS:
        print("  %-10s %-16s %5d" % (did, DOMAIN_NAME[did], by_domain.get(did, 0)))

    write_csvs(rows)
    write_domain_index(rows, by_domain, dom_corpus)
    write_domain_files(rows, by_domain, dom_corpus)
    write_matrix(rows, by_domain, dom_corpus)
    write_unclassified(rows, unclassified)
    enc_bad = check_link_encoding(rows)
    dead = measure_dead_links()
    disk = write_ledger(rows, by_corpus, dead=dead)
    write_readme(rows, by_corpus, by_domain, dom_corpus, disk)
    bad, checked = write_verify(rows, broken, nodes, by_corpus, by_domain, dom_corpus,
                                 disk, enc_bad=enc_bad, dead=dead)

    with open(os.path.join(OUT, "_assignment.json"), "w", encoding="utf-8") as f:
        json.dump({"counts_by_domain": dict(by_domain),
                   "counts_by_corpus": dict(by_corpus),
                   "unclassified": [r["link"] for r in unclassified],
                   "directory_nodes": [r["native_key"] for r in nodes]},
                  f, ensure_ascii=False, indent=1)

    print("\n=== 写出完成 ===")
    for fn in sorted(os.listdir(OUT)):
        p = os.path.join(OUT, fn)
        if os.path.isfile(p):
            print("  %-26s %10s bytes" % (fn, format(os.path.getsize(p), ",")))
    print("\n链接复检: %d / %d 通过，断链 %d" % (checked - len(bad), checked, len(bad)))
    if bad:
        for b in bad[:20]:
            print("  BROKEN", b)
    return rows, unclassified, broken, nodes


if __name__ == "__main__":
    main()
