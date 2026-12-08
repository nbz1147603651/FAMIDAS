#!/usr/bin/env python3
"""
build_catalog.py — 从资源页抽取「路径 / 支持方法 / 是否有示例」清单，
生成 API 资源目录（API_CATALOG.md）与结构化 JSON。
"""
import json
import os
import re
from collections import Counter, defaultdict

OUT = r"D:\VScode_mac\FAMIDAS\midas-api"


def read_md(p):
    return open(os.path.join(OUT, p["md"]), encoding="utf-8").read()


def strip_md(s):
    s = s.replace("**", "").replace("`", "").replace("~~", "")
    s = re.sub(r"^#{1,6}\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*>\s*", "", s, flags=re.M)
    return s.strip()


def get_section(md, label):
    """取 '##### <label>' 到下一个同级标题之间的正文（容忍 ** 加粗）。"""
    pat = re.compile(r"^#{2,6}\s*\**\s*" + re.escape(label) + r"\s*\**.*?$", re.M)
    m = pat.search(md)
    if not m:
        return None
    rest = md[m.end():]
    nxt = re.search(r"^#{2,6}\s+", rest, re.M)
    return rest[:nxt.start()] if nxt else rest


def table_cells(section):
    """从一个 Markdown 表格里取出所有单元格文本。"""
    cells = []
    for line in section.split("\n"):
        line = line.strip()
        if not line.startswith("|"):
            continue
        parts = [c.strip() for c in line.strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in parts):
            continue
        for c in parts:
            if c and c not in ("", "---"):
                cells.append(strip_md(c))
    return cells


def main():
    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    pages = man["pages"]
    tree = {p["id"]: p for p in pages}

    URI_LABELS = ["Input URI", "\u8f93\u5165URI", "InputURI"]
    METHOD_LABELS = ["Active Methods", "\u65b9\u6cd5", "Active Method"]

    def first_section(md, labels):
        for lab in labels:
            sec = get_section(md, lab)
            if sec is not None:
                return sec
        return None

    rows = []
    for p in pages:
        md = read_md(p)
        uri_sec = first_section(md, URI_LABELS)
        if uri_sec is None:
            continue
        uri_cells = table_cells(uri_sec)
        uri = uri_cells[0] if uri_cells else ""
        m_sec = first_section(md, METHOD_LABELS)
        methods = table_cells(m_sec) if m_sec else []
        # 字段定义有两种位置：显式 "JSON Schema" 段，或 "Input Data Form" 段里的
        # __DESC__/__TYPE__ 结构化定义。两者都算「有字段定义」。
        has_schema_hdr = "JSON Schema" in md
        has_defs = ("__DESC__" in md) or ("__TYPE__" in md)
        form_sec = first_section(md, ["Input Data Form", "The required Input Data",
                                      "Input JSON format"])
        has_schema = has_schema_hdr or has_defs or form_sec is not None
        has_example = bool(re.search(r"^#{2,6}\s*\**\s*[^\n]*Example", md, re.M))
        n_code = md.count("```")
        rows.append({
            "title": p["title"],
            "md": p["md"],
            "url": p["url"],
            "uri": uri,
            "methods": methods[0] if methods else "",
            "schema": has_schema,
            "schema_header": has_schema_hdr,
            "field_defs": has_defs,
            "example": has_example,
            "code_blocks": n_code // 2,
            "chars": p["chars"],
            "breadcrumb": " > ".join(p["breadcrumb"]),
        })

    rows.sort(key=lambda r: r["breadcrumb"])
    out_json = os.path.join(OUT, "_catalog.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)

    print("resource pages found:", len(rows))
    mc = Counter()
    for r in rows:
        mc[r["methods"]] += 1
    print("\nmethod distribution:")
    for m, c in mc.most_common():
        print("  %-40s %d" % (m, c))

    print("\nURI samples:")
    for r in rows[:15]:
        print("  %-52s | %s" % (r["uri"][:52], r["methods"][:40]))

    # 生成 Markdown 目录
    lines = ["# MIDAS Open API 资源目录", "",
             "由 `JSON手册` 等章节的页面自动抽取：每个资源页都含 `Input URI` 与 `Active Methods` 段。",
             "",
             "`字段定义` 列表示该资源页给出了键的类型/含义说明，"
             "可能写在 `JSON Schema` 段，也可能写在 `Input Data Form` 段（`__DESC__`/`__TYPE__` 结构）。",
             "",
             "| 资源 | 请求路径 | 支持方法 | 字段定义 | 示例 | 页面 |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        link = r["md"]          # 目录在输出根目录，链接需带 pages/ 前缀
        lines.append("| %s | `%s` | %s | %s | %s | [打开](%s) |"
                     % (r["title"][:50], r["uri"][:70], r["methods"][:46],
                        "✅" if r["schema"] else "—",
                        "✅" if r["example"] else "—", link))
    with open(os.path.join(OUT, "API_CATALOG.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\nwrote API_CATALOG.md and _catalog.json")


if __name__ == "__main__":
    main()
