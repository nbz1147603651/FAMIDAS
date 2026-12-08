#!/usr/bin/env python3
"""
build_unified.py — 【已被 build_knowledge.py 取代，保留仅作可复现记录】

原始版本：把 FAMIDAS 里分散的 MIDAS 知识资产整理成一套成体系的索引层。
现行版本：`_tools\\build_knowledge.py`（增加能力域分类、跨语料导航、语料台账、
真实路径映射、链接可达性断言、动态校验数字）。
本脚本的输出改写到 `MIDAS知识总纲\\_legacy\\`，避免覆盖现行产物。
"""
import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict

FAM = r"D:\VScode_mac\FAMIDAS"
OUT = os.path.join(FAM, "MIDAS知识总纲")
LEGACY = os.path.join(OUT, "_legacy")
os.makedirs(LEGACY, exist_ok=True)
PAGES = os.path.join(LEGACY, "pages")
os.makedirs(PAGES, exist_ok=True)

STATS = {"rows": 0, "missing": 0}


def norm(s):
    return re.sub(r"\s+", " ", (s or "").strip())


def sha(p, n=1 << 20):
    h = hashlib.md5()
    with open(p, "rb") as f:
        while True:
            b = f.read(n)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ 语料定义
CORPORA = [
    {
        "id": "civilnx",
        "name": "midas Civil NX 在线帮助",
        "product": "midas Civil NX",
        "kind": "软件操作手册（GUI/建模/分析/结果/设计）",
        "root": os.path.join(FAM, "midas-help", "CivilNX"),
        "index": os.path.join(FAM, "midas-help", "CivilNX", "INDEX.md"),
        "manifest": os.path.join(FAM, "midas-help", "CivilNX", "manifest.json"),
        "topics": os.path.join(FAM, "midas-help", "CivilNX", "topics.csv"),
        "source": "D:\\MIDAS\\Midas Civil NX\\CVLw.chm",
        "pages_dir": os.path.join(FAM, "midas-help", "CivilNX"),
    },
    {
        "id": "civildesigner",
        "name": "midas Civil Designer 在线帮助",
        "product": "midas Civil Designer",
        "kind": "施工图设计软件操作手册",
        "root": os.path.join(FAM, "midas-help", "CivilDesigner"),
        "index": os.path.join(FAM, "midas-help", "CivilDesigner", "INDEX.md"),
        "manifest": os.path.join(FAM, "midas-help", "CivilDesigner", "manifest.json"),
        "topics": os.path.join(FAM, "midas-help", "CivilDesigner", "topics.csv"),
        "source": "D:\\MIDAS\\Civil Designer\\Online Help\\CivilDesigner.chm",
        "pages_dir": os.path.join(FAM, "midas-help", "CivilDesigner"),
    },
    {
        "id": "gsd",
        "name": "midas GSD 在线帮助",
        "product": "midas GSD",
        "kind": "地质勘察数据处理软件手册",
        "root": os.path.join(FAM, "midas-help", "GSD"),
        "index": os.path.join(FAM, "midas-help", "GSD", "INDEX.md"),
        "manifest": os.path.join(FAM, "midas-help", "GSD", "manifest.json"),
        "topics": os.path.join(FAM, "midas-help", "GSD", "topics.csv"),
        "source": "D:\\MIDAS\\Midas Civil NX\\midas GSD\\GSD.chm",
        "pages_dir": os.path.join(FAM, "midas-help", "GSD"),
    },
    {
        "id": "pbim",
        "name": "预制梁建模用户手册（PBIM）",
        "product": "midas Civil NX · PBIM 扩展",
        "kind": "预制梁参数化建模手册",
        "root": os.path.join(FAM, "midas-help", "PBIM"),
        "index": os.path.join(FAM, "midas-help", "PBIM", "INDEX.md"),
        "manifest": os.path.join(FAM, "midas-help", "PBIM", "manifest.json"),
        "topics": os.path.join(FAM, "midas-help", "PBIM", "topics.csv"),
        "source": "D:\\MIDAS\\Midas Civil NX\\MdExtTools\\common_res\\data\\PBIM\\预制梁建模用户手册.chm",
        "pages_dir": os.path.join(FAM, "midas-help", "PBIM"),
    },
    {
        "id": "pdf",
        "name": "MIDAS PDF 手册",
        "product": "midas Civil NX",
        "kind": "SPC 手册 + Civil link for Revit 手册",
        "root": os.path.join(FAM, "midas-help", "PDF"),
        "index": None,
        "manifest": None,
        "topics": None,
        "source": "D:\\MIDAS\\...\\SPC_Manual.pdf, midas Civil link for revit structure.pdf",
        "pages_dir": os.path.join(FAM, "midas-help", "PDF"),
    },
    {
        "id": "designer",
        "name": "方案设计师 V2026 帮助（文本导出）",
        "product": "方案设计师 V2026 企业版（同豪）",
        "kind": "桥梁施工图设计软件操作手册",
        "root": os.path.join(FAM, "帮助文本"),
        "index": os.path.join(FAM, "帮助文本", "方案设计师2026帮助_目录.md"),
        "manifest": os.path.join(FAM, "帮助文本", "方案设计师2026帮助_索引.json"),
        "topics": None,
        "source": "D:\\Program Files\\Tonghao\\方案设计师V2026企业版\\Help\\方案设计师2026帮助.chm",
        "pages_dir": os.path.join(FAM, "帮助文本", "页面"),
    },
    {
        "id": "api",
        "name": "midas Civil NX API 用户手册（Wolai 知识库）",
        "product": "midas Civil NX",
        "kind": "Open API 规范（REST/WebSocket/JSON/端点目录）",
        "root": os.path.join(FAM, "midas-api"),
        "index": os.path.join(FAM, "midas-api", "INDEX.md"),
        "manifest": os.path.join(FAM, "midas-api", "manifest.json"),
        "topics": os.path.join(FAM, "midas-api", "topics.csv"),
        "source": "https://www.wolai.com/midasit/pgwwxjjUbjMa7CkMJRtAhC",
        "pages_dir": os.path.join(FAM, "midas-api", "pages"),
    },
]

# 架构分析（不是「帮助文档」，是二进制架构知识，单列一类）
ARCH_DIR = os.path.join(FAM, "架构分析")


# ------------------------------------------------------------------ 采集各语料页面
def read_topics_csv(path):
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def collect_civilnx_like(c):
    """CivilNX / CivilDesigner / GSD / PBIM。

    manifest.json 的 pages[] 是全部页面（含未列入目录的孤立页），toc[] 是目录树。
    两者合并，得到既完整又有层级的清单。
    """
    man = json.load(open(c["manifest"], encoding="utf-8"))
    pages = man["pages"]
    toc = man["toc"]

    # 建立 src -> (depth, breadcrumb) 的目录映射
    toc_by_src = {}
    for t in toc:
        s = (t.get("src") or "").strip()
        if s:
            toc_by_src.setdefault(s, t)

    out = []
    for p in pages:
        md = (p.get("md") or "").strip()
        src = (p.get("src") or "").strip()
        full = os.path.join(c["pages_dir"], md.replace("/", os.sep)) if md else None
        exists = bool(full and os.path.exists(full))
        if md and not exists:
            STATS["missing"] += 1
        t = toc_by_src.get(src)
        out.append({
            "corpus": c["id"],
            "corpus_name": c["name"],
            "product": c["product"],
            "depth": int(t.get("depth")) if t else -1,   # -1 = 未列入目录
            "title": norm(p.get("title")),
            "breadcrumb": norm(t.get("breadcrumb")) if t else "",
            "src": src,
            "md": md,
            "file": ("%s/%s" % (c["id"], md)) if md else "",
            "exists": exists,
            "chars": int(p.get("chars") or 0),
            "images": int(p.get("images") or 0),
            "in_toc": bool(p.get("in_toc")),
            "native_key": "src=%s" % src,
        })
    return out


def collect_designer():
    c = next(x for x in CORPORA if x["id"] == "designer")
    idx = json.load(open(c["manifest"], encoding="utf-8"))
    out = []
    for e in idx["entries"]:
        f = e.get("file") or ""
        exists = bool(f) and os.path.exists(os.path.join(c["root"], f.replace("/", os.sep)))
        if f and not exists:
            STATS["missing"] += 1
        out.append({
            "corpus": "designer",
            "corpus_name": c["name"],
            "product": c["product"],
            "depth": int(e.get("depth") or 0),
            "title": norm(e.get("title")),
            "breadcrumb": "",
            "src": e.get("path") or "",
            "md": f,
            "file": ("designer/" + f) if f else "",
            "exists": exists,
            "chars": int(e.get("chars") or 0),
            "native_key": "no=%s" % (e.get("no") or ""),
            "no": e.get("no") or "",
            "images": e.get("images") or 0,
        })
    # 章节目录
    sec_dir = os.path.join(c["root"], "章节")
    for fn in sorted(os.listdir(sec_dir)):
        if not fn.endswith(".md"):
            continue
        out.append({
            "corpus": "designer", "corpus_name": c["name"], "product": c["product"],
            "depth": 0, "title": norm(os.path.splitext(fn)[0]),
            "breadcrumb": "章节合并", "src": "", "md": "章节/" + fn,
            "file": "designer/章节/" + fn,
            "exists": os.path.exists(os.path.join(sec_dir, fn)),
            "chars": os.path.getsize(os.path.join(sec_dir, fn)),
            "native_key": "章节=%s" % fn, "no": "", "images": 0,
        })
    return out


def collect_api():
    c = next(x for x in CORPORA if x["id"] == "api")
    man = json.load(open(c["manifest"], encoding="utf-8"))
    out = []
    for p in man["pages"]:
        full = os.path.join(c["root"], p["md"].replace("/", os.sep))
        exists = os.path.exists(full)
        if not exists:
            STATS["missing"] += 1
        out.append({
            "corpus": "api",
            "corpus_name": c["name"],
            "product": c["product"],
            "depth": int(p.get("depth") or 0),
            "title": norm(p.get("title")),
            "breadcrumb": " > ".join(p.get("breadcrumb") or []),
            "src": p.get("url") or "",
            "md": p["md"],
            "file": ("api/" + p["md"]) if not p["md"].startswith("pages/") else p["md"],
            "exists": exists,
            "chars": int(p.get("chars") or 0),
            "native_key": "page_id=%s" % p["id"],
            "page_id": p["id"],
        })
    return out


def collect_pdf():
    c = next(x for x in CORPORA if x["id"] == "pdf")
    out = []
    for fn in sorted(os.listdir(c["pages_dir"])):
        if not fn.endswith(".md"):
            continue
        full = os.path.join(c["pages_dir"], fn)
        out.append({
            "corpus": "pdf", "corpus_name": c["name"], "product": c["product"],
            "depth": 0, "title": norm(os.path.splitext(fn)[0]),
            "breadcrumb": "PDF 手册", "src": fn, "md": fn,
            "file": "pdf/" + fn, "exists": os.path.exists(full),
            "chars": os.path.getsize(full),
            "native_key": "pdf=%s" % fn,
        })
    return out


def main():
    all_rows = []
    for c in CORPORA:
        if c["id"] in ("civilnx", "civildesigner", "gsd", "pbim"):
            all_rows += collect_civilnx_like(c)
        elif c["id"] == "designer":
            all_rows += collect_designer()
        elif c["id"] == "api":
            all_rows += collect_api()
        elif c["id"] == "pdf":
            all_rows += collect_pdf()
    print("collected rows:", len(all_rows))
    print("missing file refs:", STATS["missing"])

    # 统一清单 CSV
    cols = ["corpus", "product", "depth", "title", "breadcrumb", "chars",
            "file", "src", "native_key", "exists"]
    with open(os.path.join(LEGACY, "全部页面清单.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in all_rows:
            w.writerow(r)

    with open(os.path.join(LEGACY, "_all_rows.json"), "w", encoding="utf-8") as f:
        json.dump(all_rows, f, ensure_ascii=False, indent=1)

    by_corpus = Counter(r["corpus"] for r in all_rows)
    print("\nper corpus:")
    for k, v in by_corpus.most_common():
        sub = [r for r in all_rows if r["corpus"] == k]
        print("  %-16s %5d rows, %12s chars, pages_with_file=%d"
              % (k, v, format(sum(r["chars"] for r in sub), ","),
                 sum(1 for r in sub if r["exists"])))


if __name__ == "__main__":
    main()
