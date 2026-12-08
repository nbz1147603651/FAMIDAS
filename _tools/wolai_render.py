#!/usr/bin/env python3
"""
wolai_render.py — 把已抓取的 Wolai 原始块 JSON 渲染为 Agent 可读 Markdown。

输入: <out>/_raw/<page_id>.json  +  <out>/manifest.json (页面树)
输出: <out>/pages/*.md, INDEX.md, topics.csv, _report.md
"""
import argparse
import csv
import json
import os
import re
import unicodedata
from collections import Counter

# ---------------------------------------------------------------- 文本渲染
HEAD_LEVEL = {"header": 2, "midHeader": 3, "subHeader": 4, "tinyHeader": 5}


def token_plain(tokens):
    """取富文本的纯文本（不处理标记）。"""
    if isinstance(tokens, str):
        return tokens
    if not isinstance(tokens, list):
        return ""
    parts = []
    for tok in tokens:
        if isinstance(tok, str):
            parts.append(tok)
        elif isinstance(tok, (list, tuple)) and tok:
            parts.append(str(tok[0]))
    return "".join(parts)


def render_tokens(tokens, link_resolver=None, plain=False):
    """富文本 -> Markdown。链接目标在 mark 数组第二个元素里。

    plain=True 时输出纯文本（不加 Markdown 标记），用于完整性核对。
    """
    if isinstance(tokens, str):
        return tokens
    if not isinstance(tokens, list):
        return ""
    out = []
    for tok in tokens:
        if isinstance(tok, str):
            out.append(tok)
            continue
        if not isinstance(tok, (list, tuple)) or not tok:
            continue
        text = str(tok[0])
        marks = tok[1] if len(tok) > 1 and isinstance(tok[1], list) else []
        kinds = {}
        for m in marks:
            if isinstance(m, (list, tuple)) and m:
                kinds[str(m[0])] = list(m[1:])
        if ("Link" in kinds or "BiLink" in kinds) and link_resolver and not plain:
            target = (kinds.get("Link") or kinds.get("BiLink") or [None])[0]
            if target:
                resolved = link_resolver(str(target), "BiLink" in kinds)
                if resolved:
                    text = f"[{text}]({resolved})"
        if not plain:
            for mk in kinds:
                if mk == "B":
                    text = f"**{text}**"
                elif mk == "i":
                    text = f"*{text}*"
                elif mk == "s":
                    text = f"~~{text}~~"
                elif mk == "u":
                    text = f"<u>{text}</u>"
                elif mk in ("c", "Code"):
                    text = f"`{text}`"
        out.append(text)
    return "".join(out)


def attr_tokens(value, *keys):
    """取 attributes 中第一个存在的键的 token 数据。"""
    attrs = value.get("attributes") or {}
    for k in keys:
        if k in attrs and attrs[k]:
            return attrs[k]
    return None


def plain_of(value, *keys):
    toks = attr_tokens(value, *keys)
    if toks is None:
        return ""
    return token_plain(toks)


# ---------------------------------------------------------------- 表格
def _collect_cell_text(cid, blocks, link_resolver, plain=False, depth=0):
    """表格单元格的完整文本：单元格自身标题 + 其所有子孙块的文本。"""
    if depth > 6 or cid not in blocks:
        return ""
    val = blocks[cid].get("value") or {}
    parts = []
    attrs = val.get("attributes") or {}
    if attrs.get("title"):
        t = render_tokens(attrs["title"], link_resolver, plain).strip()
        if t:
            parts.append(t)
    for kid in (val.get("sub_nodes") or []):
        if kid in blocks:
            sub = _collect_cell_text(kid, blocks, link_resolver, plain, depth + 1)
            if sub:
                parts.append(sub)
    return "\n".join(parts)


def _cell_text(cell, blocks, link_resolver, plain=False):
    if not isinstance(cell, dict):
        return str(cell)
    a = cell.get("attributes") or {}
    if a.get("title"):
        return render_tokens(a["title"], link_resolver, plain)
    cid = cell.get("id")
    if cid and cid in blocks:
        t = _collect_cell_text(cid, blocks, link_resolver, plain)
        if t:
            return t
    return ""


def render_table_rows(rows, blocks, link_resolver, plain=False):
    grid = []
    for row in rows or []:
        if isinstance(row, dict):
            cols = row.get("column") or row.get("columns") or []
        elif isinstance(row, (list, tuple)):
            cols = row
        else:
            continue
        out_row = []
        for c in cols:
            if isinstance(c, dict):
                out_row.append(_cell_text(c, blocks, link_resolver, plain))
            elif isinstance(c, str) and c in blocks:
                out_row.append(_collect_cell_text(c, blocks, link_resolver, plain))
            else:
                out_row.append("")
        if any(x.strip() for x in out_row):
            grid.append([x.replace("\n", "<br>").replace("|", "\\|") for x in out_row])
    if not grid:
        return []
    width = max(len(r) for r in grid)
    grid = [r + [""] * (width - len(r)) for r in grid]
    lines = ["| " + " | ".join(grid[0]) + " |",
             "| " + " | ".join(["---"] * width) + " |"]
    for r in grid[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return lines


def render_simple_table(value, blocks, link_resolver, plain=False):
    attrs = value.get("attributes") or {}
    cells = attrs.get("cells")
    if isinstance(cells, str):
        try:
            cells = json.loads(cells)
        except Exception:
            cells = []
    return render_table_rows(cells, blocks, link_resolver, plain)


def render_new_table(value, blocks, link_resolver, plain=False):
    attrs = value.get("attributes") or {}
    new_cells = attrs.get("new_cells") or []
    rows = []
    for row in new_cells:
        cols = row.get("column") if isinstance(row, dict) else row
        rows.append([{"id": c} for c in (cols or [])])
    return render_table_rows(rows, blocks, link_resolver, plain)


# ---------------------------------------------------------------- 媒体
def _first_path(v):
    if isinstance(v, list) and v and isinstance(v[0], list) and v[0]:
        return str(v[0][0])
    if isinstance(v, list) and v and isinstance(v[0], str):
        return v[0]
    return ""


def render_image(value, bid, media_map):
    attrs = value.get("attributes") or {}
    path = _first_path(attrs.get("img"))
    bucket = _first_path(attrs.get("bucket"))
    dims = attrs.get("dimensions") or []
    wh = ""
    if dims and isinstance(dims[0], dict):
        wh = f"{dims[0].get('width')}x{dims[0].get('height')}"
    alt = token_plain(attrs.get("title") or "") or "图片"
    local = media_map.get((bid, "img"))
    if local:
        # md 位于 pages/ 下，媒体位于上一级
        return [f"![{alt}](../{local})", f"<!-- 原图 bucket={bucket} 尺寸={wh} -->"]
    if path:
        return [f"![{alt}]({path})", f"<!-- 原图 bucket={bucket} 尺寸={wh} -->"]
    return [f"<!-- 图片(无路径) bucket={bucket} 尺寸={wh} -->"]


def render_video(value, bid, media_map):
    attrs = value.get("attributes") or {}
    path = _first_path(attrs.get("video"))
    bucket = _first_path(attrs.get("bucket"))
    title = token_plain(attrs.get("title") or "") or "视频"
    local = media_map.get((bid, "video"))
    tgt = ("../" + local) if local else path
    if tgt:
        return [f"🎬 {title} — {tgt}", f"<!-- 视频 bucket={bucket} -->"]
    return [f"<!-- 视频(无路径) bucket={bucket} -->"]


def render_file(value, bid, media_map):
    attrs = value.get("attributes") or {}
    alias = _first_path(attrs.get("alias"))
    path = _first_path(attrs.get("file"))
    size = _first_path(attrs.get("size"))
    bucket = _first_path(attrs.get("bucket"))
    local = media_map.get((bid, "file"))
    name = alias or (os.path.basename(path) if path else "附件")
    tgt = ("../" + local) if local else path
    sz = f"{int(size):,} 字节" if size.isdigit() else ""
    return [f"📎 {name}" + (f"（{sz}）" if sz else "") + (f" — {tgt}" if tgt else ""),
            f"<!-- 附件 bucket={bucket} 原始路径={path} -->"]


def render_bookmark(value):
    attrs = value.get("attributes") or {}
    src = attrs.get("source") or ""
    rich = attrs.get("rich_media") or []
    lines = []
    t = token_plain(attrs.get("title") or "")
    if t and src:
        lines.append(f"- [{t}]({src})")
    elif src:
        lines.append(f"- <{src}>")
    for rm in rich[:1]:
        if isinstance(rm, dict):
            rt = rm.get("title") or ""
            rd = rm.get("description") or ""
            if rt:
                lines.append(f"  - 标题：{rt}")
            if rd:
                lines.append(f"  - 摘要：{rd}")
            host = rm.get("hostname") or ""
            if host:
                lines.append(f"  - 站点：{host}")
    return lines


# ---------------------------------------------------------------- 块渲染
def render_block(bid, value, blocks, ctx, depth=0):
    """渲染单个块及其所有子块。返回 Markdown 行列表。"""
    btype = value.get("type") or "text"
    lr = ctx["link_resolver"]
    media_map = ctx["media_map"]
    lines = []
    kids = [k for k in (value.get("sub_nodes") or []) if k in blocks]
    indent = "  " * depth

    if btype == "text":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if t:
            lines.append(indent + t)
    elif btype in HEAD_LEVEL:
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if t:
            lines.append("#" * HEAD_LEVEL[btype] + " " + t)
    elif btype == "bullList":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if t:
            lines.append(indent + "- " + t)
    elif btype == "enumList":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        start = (value.get("attributes") or {}).get("list_start_index")
        idx = start if isinstance(start, int) else 1
        if t:
            lines.append(f"{indent}{idx}. " + t)
        ctx["enum_counter"] = idx
    elif btype == "todoList":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        checked = (value.get("attributes") or {}).get("checked")
        mark = "x" if checked else " "
        if t:
            lines.append(f"{indent}- [{mark}] " + t)
    elif btype == "quote":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if t:
            if ctx.get("plain"):
                lines.extend(t.split("\n"))
            else:
                for ln in t.split("\n"):
                    lines.append("> " + ln)
    elif btype == "callout":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if not ctx.get("plain"):
            lines.append("> [!NOTE]")
        if t:
            if ctx.get("plain"):
                lines.extend(t.split("\n"))
            else:
                for ln in t.split("\n"):
                    lines.append("> " + ln)
    elif btype == "toggleList":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if t:
            lines.append(t if ctx.get("plain") else indent + "**" + t + "**")
    elif btype == "code":
        code = token_plain(attr_tokens(value, "title") or attr_tokens(value, "code") or "")
        lang = str((value.get("attributes") or {}).get("language") or "")
        if code.strip():
            if ctx.get("plain"):
                lines.extend(code.split("\n"))
            else:
                lines.append(indent + "```" + lang)
                lines.extend((indent + ln) for ln in code.split("\n"))
                lines.append(indent + "```")
    elif btype == "divider":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        lines.append("---")
        if t:
            lines.append(indent + t)
    elif btype == "image":
        lines.extend(render_image(value, bid, media_map))
    elif btype == "video":
        lines.extend(render_video(value, bid, media_map))
    elif btype == "file":
        lines.extend(render_file(value, bid, media_map))
    elif btype == "bookmark":
        lines.extend(render_bookmark(value))
    elif btype == "simpleTable":
        lines.extend(render_simple_table(value, blocks, lr, ctx.get("plain")))
    elif btype == "table":
        lines.extend(render_new_table(value, blocks, lr, ctx.get("plain")))
    elif btype == "tableCell":
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if t:
            lines.append(indent + t)
    elif btype == "page":
        t = token_plain(attr_tokens(value, "title") or "")
        link = ctx["page_link"].get(bid)
        if link:
            lines.append(indent + f"**子页面：** [{t or link}]({link})")
        elif t:
            lines.append(indent + f"**子页面：** {t}")
    elif btype in ("row", "column"):
        pass
    else:
        t = render_tokens(attr_tokens(value, "title") or [], lr, ctx.get("plain")).strip()
        if t:
            lines.append(indent + t)

    # 递归子块
    child_depth = depth
    if btype in ("bullList", "enumList", "todoList"):
        child_depth = depth + 1
    for cid in kids:
        cv = (blocks[cid].get("value") or {})
        if btype == "enumList":
            # enumList 子项沿用编号
            pass
        sub = render_block(cid, cv, blocks, ctx, child_depth)
        lines.extend(sub)
    return lines


def render_body(pid, page_value, blocks, ctx):
    """按 page block 的 sub_nodes 顺序渲染页面正文。"""
    lines = []
    order = [k for k in (page_value.get("sub_nodes") or []) if k in blocks]
    rendered = set(order)
    # 兜底：父级为本页但不在 sub_nodes 中的块
    for k, v in blocks.items():
        val = v.get("value") or {}
        if val.get("parent_id") == pid and k not in rendered:
            order.append(k)
            rendered.add(k)
    for bid in order:
        val = blocks[bid].get("value") or {}
        if val.get("type") in ("row", "column"):
            for cid in [x for x in (val.get("sub_nodes") or []) if x in blocks]:
                lines.extend(render_block(cid, blocks[cid].get("value") or {}, blocks, ctx))
        else:
            lines.extend(render_block(bid, val, blocks, ctx))
    return lines


# ---------------------------------------------------------------- 命名
def slugify(title, pid, used):
    base = unicodedata.normalize("NFKC", title).strip()
    base = re.sub(r"[\\/:*?\"<>|\r\n\t]+", " ", base)
    base = re.sub(r"\s+", " ", base).strip(" .")
    base = re.sub(r"[#*`~$!]", "", base).strip()
    if not base:
        base = "page"
    if len(base) > 60:
        base = base[:60].rstrip()
    name = base
    n = 2
    while name.lower() in used:
        name = f"{base}-{n}"
        n += 1
    used.add(name.lower())
    return f"{name}__{pid[:8]}"


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--media-map", default="")
    args = ap.parse_args()
    out = args.out_dir
    raw_dir = os.path.join(out, "_raw")
    pages_dir = os.path.join(out, "pages")
    os.makedirs(pages_dir, exist_ok=True)

    manifest_path = os.path.join(out, "manifest.json")
    man = json.load(open(manifest_path, encoding="utf-8"))
    site = man["site"]
    tree = {p["id"]: p for p in man["pages"]}

    media_map = {}
    if args.media_map and os.path.exists(args.media_map):
        mm = json.load(open(args.media_map, encoding="utf-8"))
        for k, v in mm.items():
            bid, kind = k.split("|", 1)
            media_map[(bid, kind)] = v

    used = set()
    slug_of = {}
    for pid, p in tree.items():
        slug_of[pid] = slugify(p.get("title") or pid, pid, used)

    def link_resolver(target, is_bilink):
        t = target.lstrip("/")
        if t in slug_of:
            return f"{slug_of[t]}.md"
        return None

    page_link = {pid: f"{slug_of[pid]}.md" for pid in tree}
    ctx = {"link_resolver": link_resolver, "page_link": page_link, "media_map": media_map}

    manifest = []
    csv_rows = []
    missing = []
    type_counter = Counter()
    for pid, p in tree.items():
        raw_path = os.path.join(raw_dir, pid + ".json")
        blocks = json.load(open(raw_path, encoding="utf-8")) if os.path.exists(raw_path) else {}
        pv = (blocks.get(pid) or {}).get("value")
        if pv is None:
            for k, v in blocks.items():
                if (v.get("value") or {}).get("type") == "page":
                    pv = v.get("value")
                    break
        title = p.get("title") or (token_plain((pv or {}).get("attributes", {}).get("title") or []) or pid)
        body = render_body(pid, pv or {}, blocks, ctx) if pv else []
        if not body and blocks:
            for k, v in blocks.items():
                val = v.get("value") or {}
                if val.get("type") != "page":
                    body.extend(render_block(k, val, blocks, ctx))

        crumbs = []
        cur = p.get("parent")
        while cur:
            crumbs.append(tree.get(cur, {}).get("title") or cur)
            cur = tree.get(cur, {}).get("parent")
        crumbs.reverse()

        md = [f"# {title}", ""]
        md.append(f"- 来源页面: `{site}/{pid}`")
        md.append(f"- 目录位置: {' > '.join(crumbs) if crumbs else '(根)'} > {title}")
        md.append(f"- 页面 ID: `{pid}`")
        kids = p.get("children") or []
        if kids:
            md.append("- 子页面: " + "、".join(
                f"[{tree.get(k, {}).get('title') or k}]({slug_of[k]}.md)" for k in kids))
        md.append("")
        md.extend(body)
        md.append("")
        text = "\n".join(md)
        with open(os.path.join(pages_dir, slug_of[pid] + ".md"), "w", encoding="utf-8") as f:
            f.write(text)

        # 完整性核对：用「纯文本」版本比对，避免 Markdown 标记造成假阳性
        pctx = dict(ctx)
        pctx["plain"] = True
        plain_body = render_body(pid, pv or {}, blocks, pctx) if pv else []
        plain_text = "\n".join(plain_body)
        md_norm = re.sub(r"\s+", "", plain_text)
        lost = []
        for k, v in blocks.items():
            val = v.get("value") or {}
            t = val.get("type")
            type_counter[t] += 1
            if val.get("page_id") != pid:
                continue
            raw_text = ""
            for key in ("title", "content", "text", "code"):
                toks = (val.get("attributes") or {}).get(key)
                if toks:
                    raw_text = token_plain(toks)
                    break
            raw_text = raw_text.strip()
            if raw_text and re.sub(r"\s+", "", raw_text) not in md_norm:
                lost.append((k, t, raw_text[:80]))
        if lost:
            missing.append({"page": pid, "title": title, "lost": lost})

        manifest.append({
            "id": pid, "title": title, "depth": p.get("depth", 0), "parent": p.get("parent"),
            "children": kids, "url": f"{site}/{pid}", "md": f"pages/{slug_of[pid]}.md",
            "chars": len(text), "blocks": len(blocks), "breadcrumb": crumbs,
        })
        csv_rows.append({
            "depth": p.get("depth", 0), "title": title,
            "breadcrumb": " > ".join(crumbs + [title]), "page_id": pid,
            "url": f"{site}/{pid}", "md": f"pages/{slug_of[pid]}.md",
            "chars": len(text), "blocks": len(blocks),
        })

    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"root": man["root"], "site": site, "pages": manifest,
                   "block_types": dict(type_counter), "missing_text": missing},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(out, "topics.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
        w.writeheader()
        w.writerows(csv_rows)
    write_index(out, manifest)
    write_report(out, manifest, missing, type_counter)

    total = sum(m["chars"] for m in manifest)
    print("rendered %d pages / %s chars" % (len(manifest), format(total, ",")))
    print("pages with missing text: %d" % len(missing))


def write_index(out, manifest):
    children = {}
    for m in manifest:
        children.setdefault(m["parent"], []).append(m)
    lines = ["# midas Civil NX API 用户手册 · 索引", "",
             "来源知识库：https://www.wolai.com/midasit/pgwwxjjUbjMa7CkMJRtAhC",
             "",
             "按原知识库层级组织。链接指向同目录 `pages/` 下的 Markdown。",
             "",
             "## 页面树", ""]

    def walk(pid, depth):
        for c in children.get(pid, []):
            lines.append("- " + "  " * depth + f"[{c['title'] or '(无标题)'}](pages/{c['md'].split('/')[-1]})"
                         + (f"  `{c['chars']} 字`" if c["chars"] else ""))
            walk(c["id"], depth + 1)

    walk(None, 0)
    with open(os.path.join(out, "INDEX.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def write_report(out, manifest, missing, type_counter):
    total = sum(m["chars"] for m in manifest)
    empty = [m for m in manifest if m["chars"] < 150]
    lines = ["# 导出报告", "",
             f"- 页面总数: {len(manifest)}",
             f"- 正文合计: {total:,} 字符",
             f"- 块类型统计: {json.dumps(dict(type_counter.most_common()), ensure_ascii=False)}",
             "",
             "## 完整性核对", ""]
    if missing:
        lines.append(f"**{len(missing)} 个页面存在未进入 Markdown 的文本块**，明细：")
        lines.append("")
        for m in missing[:80]:
            lines.append(f"### {m['title']} (`{m['page']}`)")
            for kid, t, raw in m["lost"][:12]:
                lines.append(f"- `{kid}` ({t}): {raw}")
            lines.append("")
    else:
        lines.append("所有页面的文本块内容均已进入 Markdown，无缺失。")
        lines.append("")
    lines += ["## 内容极短的页面", ""]
    for m in empty:
        lines.append(f"- `{m['id']}` {m['title']} ({m['chars']} 字, {m['blocks']} 块)")
    with open(os.path.join(out, "_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
