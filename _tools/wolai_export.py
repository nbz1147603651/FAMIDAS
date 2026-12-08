#!/usr/bin/env python3
"""
wolai_export.py — 把 Wolai 公开知识库导出为 Agent 可读 Markdown（含原始 JSON 存档以保证可追溯）。

三阶段：
  1) 树遍历   getSharedSubPages  -> 页面层级
  2) 内容抓取 getPageChunks      -> 每个页面的全部块（原始 JSON 落盘）
  3) 渲染     -> Markdown + INDEX.md + manifest.json + topics.csv + _report.md
"""
import argparse
import csv
import json
import os
import re
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import requests

API = "https://api.wolai.com/v1/pages/"
HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Origin": "https://www.wolai.com",
    "Referer": "https://www.wolai.com/",
}

_tls = threading.local()


def sess():
    if getattr(_tls, "s", None) is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        _tls.s = s
    return _tls.s


STATS = {"subpages": 0, "chunks": 0, "errors": 0, "retries": 0}
STAT_LOCK = threading.Lock()


def _bump(k, n=1):
    with STAT_LOCK:
        STATS[k] = STATS.get(k, 0) + n


def post(endpoint, payload, retries=4):
    for attempt in range(retries):
        try:
            r = sess().post(API + endpoint, json=payload, timeout=45)
            if r.status_code == 200:
                j = r.json()
                if j.get("code") == 1000:
                    _bump(endpoint)
                    return j.get("data")
                return None
            _bump("retries")
            time.sleep(0.8 * (attempt + 1))
        except Exception:
            _bump("retries")
            time.sleep(0.8 * (attempt + 1))
    _bump("errors")
    return None


# ------------------------------------------------------------------ tree
def plain_title(meta):
    try:
        t = meta["attributes"]["title"][0]
        return "".join(x if isinstance(x, str) else str(x[0]) for x in t)
    except Exception:
        return ""


def fetch_children(pid):
    data = post("getSharedSubPages", {"pageId": pid}) or []
    return [k for k in data if k.get("page_id") == pid and k.get("id") != pid]


def crawl_tree(root):
    nodes = {root: {"id": root, "title": "", "parent": None, "depth": 0, "children": []}}
    frontier = [root]
    depth = 0
    while frontier:
        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(fetch_children, frontier))
        nxt = []
        for parent, kids in zip(frontier, results):
            for k in kids:
                kid = k["id"]
                if kid in nodes:
                    continue
                nodes[kid] = {"id": kid, "title": plain_title(k), "parent": parent,
                              "depth": depth + 1, "children": []}
                nodes[parent]["children"].append(kid)
                nxt.append(kid)
        depth += 1
        print(f"[tree] depth={depth - 1} frontier={len(frontier)} total={len(nodes)} next={len(nxt)}", flush=True)
        frontier = nxt
    return nodes


# ------------------------------------------------------------------ blocks
def fetch_blocks(pid, limit=500):
    """取页面全部块；若 position 非空表示还有后续，需继续翻页。"""
    out = {}
    position = {"stack": []}
    seen_pos = set()
    for _ in range(200):
        d = post("getPageChunks", {"pageId": pid, "limit": limit,
                                    "position": position, "chunkNumber": 0})
        if not d:
            break
        blk = d.get("block") or {}
        for k, v in blk.items():
            out.setdefault(k, v)
        newpos = d.get("position") or {"stack": []}
        sig = json.dumps(newpos, sort_keys=True)
        if not newpos.get("stack") or sig in seen_pos:
            break
        seen_pos.add(sig)
        position = newpos
    return out


# ------------------------------------------------------------------ rich text
MARK_ORDER = ["B", "i", "s", "u", "c", "Code"]


def render_tokens(tokens, link_resolver=None):
    """Wolai 富文本 -> Markdown 文本。link_resolver(target)->(href,label) 或 None。"""
    out = []
    if not isinstance(tokens, list):
        return ""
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
        # 链接目标在 mark 的第二个元素里
        if "Link" in kinds or "BiLink" in kinds:
            target = (kinds.get("Link") or kinds.get("BiLink") or [None])[0]
            if target and link_resolver:
                resolved = link_resolver(str(target), kinds.get("BiLink") is not None)
                if resolved:
                    text = f"[{text}]({resolved})"
        for mk, mk_args in kinds.items():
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


def token_plain(tokens):
    if not isinstance(tokens, list):
        return ""
    parts = []
    for tok in tokens:
        if isinstance(tok, str):
            parts.append(tok)
        elif isinstance(tok, (list, tuple)) and tok:
            parts.append(str(tok[0]))
    return "".join(parts)


# ------------------------------------------------------------------ blocks -> md
HEAD_LEVEL = {"header": 2, "midHeader": 3, "subHeader": 4, "tinyHeader": 5}


def block_text(value):
    attrs = value.get("attributes") or {}
    for key in ("title", "content", "text", "code"):
        if attrs.get(key):
            if isinstance(attrs[key], str):
                return attrs[key]
            return render_tokens(attrs[key])
    return ""


def render_table(value, blocks, link_resolver):
    attrs = value.get("attributes") or {}
    cells = attrs.get("cells")
    if isinstance(cells, str):
        try:
            cells = json.loads(cells)
        except Exception:
            cells = []
    if not cells:
        return []
    grid = []
    for row in cells:
        col = row.get("column") if isinstance(row, dict) else row
        out_row = []
        for c in (col or []):
            if isinstance(c, dict):
                cid = c.get("id")
                txt = ""
                if cid and cid in blocks:
                    txt = block_text(blocks[cid].get("value") or {})
                if not txt:
                    a = c.get("attributes") or {}
                    txt = render_tokens(a.get("title") or [], link_resolver) if a.get("title") else ""
                out_row.append(txt.replace("\n", "<br>").replace("|", "\\|"))
            else:
                out_row.append(str(c))
        if out_row:
            grid.append(out_row)
    if not grid:
        return []
    width = max(len(r) for r in grid)
    grid = [r + [""] * (width - len(r)) for r in grid]
    lines = ["| " + " | ".join(grid[0]) + " |",
             "| " + " | ".join(["---"] * width) + " |"]
    for r in grid[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return lines


def render_image(value):
    attrs = value.get("attributes") or {}
    img = attrs.get("img")
    path = ""
    if isinstance(img, list) and img and isinstance(img[0], list) and img[0]:
        path = str(img[0][0])
    bucket = ""
    if isinstance(attrs.get("bucket"), list) and attrs["bucket"] and isinstance(attrs["bucket"][0], list):
        bucket = str(attrs["bucket"][0][0])
    dims = attrs.get("dimensions") or []
    wh = ""
    if dims and isinstance(dims[0], dict):
        wh = f"{dims[0].get('width')}x{dims[0].get('height')}"
    alt = token_plain(attrs.get("title") or []) or "图片"
    if path:
        return [f"![{alt}]({path})", f"<!-- wolai-image bucket={bucket} size={wh} -->"]
    return [f"<!-- 图片(未提供路径) bucket={bucket} size={wh} -->"]


def render_video(value):
    attrs = value.get("attributes") or {}
    vid = attrs.get("video")
    path = ""
    if isinstance(vid, list) and vid and isinstance(vid[0], list) and vid[0]:
        path = str(vid[0][0])
    title = token_plain(attrs.get("title") or []) or "视频"
    bucket = ""
    if isinstance(attrs.get("bucket"), list) and attrs["bucket"] and isinstance(attrs["bucket"][0], list):
        bucket = str(attrs["bucket"][0][0])
    if path:
        return [f"🎬 {title} — `{path}` <!-- wolai-video bucket={bucket} -->"]
    return [f"<!-- 视频(未提供路径) bucket={bucket} -->"]


def render_block(bid, value, blocks, link_resolver, depth=0, in_list=False):
    """单个 block -> Markdown 行。返回 (lines, list_children_for_parent)。"""
    btype = value.get("type") or "text"
    lines = []
    kids = [k for k in (value.get("sub_nodes") or []) if k in blocks]

    if btype == "text":
        t = block_text(value).strip()
        if t:
            lines.append(t)
    elif btype in HEAD_LEVEL:
        t = block_text(value).strip()
        if t:
            lines.append("#" * HEAD_LEVEL[btype] + " " + t)
    elif btype == "bullList":
        t = block_text(value).strip()
        if t:
            lines.append("- " + t)
    elif btype == "enumList":
        t = block_text(value).strip()
        start = (value.get("attributes") or {}).get("list_start_index")
        idx = start if isinstance(start, int) else 1
        if t:
            lines.append(f"{idx}. " + t)
        for k in kids:
            sub = render_block(k, blocks[k].get("value") or {}, blocks, link_resolver, depth + 1, True)
            lines.extend("    " + l for l in sub[0])
        return lines, []
    elif btype == "quote":
        t = block_text(value).strip()
        if t:
            for ln in t.split("\n"):
                lines.append("> " + ln)
    elif btype == "callout":
        t = block_text(value).strip()
        lines.append("> [!NOTE]")
        if t:
            for ln in t.split("\n"):
                lines.append("> " + ln)
    elif btype == "code":
        attrs = value.get("attributes") or {}
        code = ""
        lang = ""
        for k in ("code", "content", "text", "title"):
            if isinstance(attrs.get(k), str) and attrs[k].strip():
                code = attrs[k]
                break
        lang = str(attrs.get("language") or attrs.get("lang") or "")
        if code.strip():
            lines.append(f"```{lang}")
            lines.extend(code.split("\n"))
            lines.append("```")
    elif btype == "divider":
        lines.append("---")
    elif btype == "image":
        lines.extend(render_image(value))
    elif btype == "video":
        lines.extend(render_video(value))
    elif btype == "simpleTable":
        lines.extend(render_table(value, blocks, link_resolver))
    elif btype == "page":
        pass  # 子页面在页脚统一列出
    elif btype in ("row", "column"):
        pass
    else:
        t = block_text(value).strip()
        if t:
            lines.append(t)
    return lines, kids


def render_body(page_id, page_value, blocks, link_resolver):
    """渲染页面正文（按 page block 的 sub_nodes 顺序）。"""
    lines = []
    order = [k for k in (page_value.get("sub_nodes") or []) if k in blocks]
    # page block 之外的顶层块（若有）也一并渲染，避免漏内容
    seen = set(order)
    for k, v in blocks.items():
        val = v.get("value") or {}
        if val.get("parent_id") == page_id and k not in seen:
            order.append(k)
            seen.add(k)
    for bid in order:
        val = blocks[bid].get("value") or {}
        btype = val.get("type")
        if btype in ("row", "column"):
            for k in [x for x in (val.get("sub_nodes") or []) if x in blocks]:
                sub, _ = render_block(k, blocks[k].get("value") or {}, blocks, link_resolver)
                lines.extend(sub)
        else:
            sub, _ = render_block(bid, val, blocks, link_resolver)
            lines.extend(sub)
    return lines


# ------------------------------------------------------------------ slug / naming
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


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root_id")
    ap.add_argument("out_dir")
    ap.add_argument("--site", default="midasit")
    ap.add_argument("--base-url", default="https://www.wolai.com")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    out = args.out_dir
    pages_dir = os.path.join(out, "pages")
    raw_dir = os.path.join(out, "_raw")
    os.makedirs(pages_dir, exist_ok=True)
    os.makedirs(raw_dir, exist_ok=True)
    site = f"{args.base_url}/{args.site}"

    print("[1/3] 遍历页面树 ...", flush=True)
    nodes = crawl_tree(args.root_id)
    print(f"      共 {len(nodes)} 个页面", flush=True)

    print("[2/3] 抓取页面内容 ...", flush=True)
    ids = list(nodes.keys())

    def grab(pid):
        return pid, fetch_blocks(pid)

    blocks_by_page = {}
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, (pid, blk) in enumerate(ex.map(grab, ids), 1):
            blocks_by_page[pid] = blk
            with open(os.path.join(raw_dir, pid + ".json"), "w", encoding="utf-8") as f:
                json.dump(blk, f, ensure_ascii=False)
            if i % 20 == 0 or i == len(ids):
                print(f"      {i}/{len(ids)}", flush=True)

    # 根页面自身的标题
    root_blk = blocks_by_page.get(args.root_id, {})
    if root_blk.get(args.root_id):
        rv = root_blk[args.root_id].get("value") or {}
        if not nodes[args.root_id]["title"]:
            nodes[args.root_id]["title"] = plain_title(rv)

    print("[3/3] 渲染 Markdown ...", flush=True)
    used = set()
    slug_of = {}
    for pid, n in nodes.items():
        slug_of[pid] = slugify(n["title"] or n["id"], pid, used)

    def link_resolver(target, is_bilink):
        t = target.lstrip("/")
        if t in slug_of:
            return f"{slug_of[t]}.md"
        return None

    manifest = []
    csv_rows = []
    missing_text = []
    for pid in ids:
        n = nodes[pid]
        blk = blocks_by_page.get(pid, {})
        pv = (blk.get(pid) or {}).get("value")
        if pv is None:
            for k, v in blk.items():
                if (v.get("value") or {}).get("type") == "page":
                    pv = v.get("value")
                    break
        title = n["title"] or (plain_title(pv) if pv else pid)
        body = render_body(pid, pv or {}, blk, link_resolver) if pv else []
        # 兜底：page block 缺失时，把所有块渲染出来
        if not body and blk:
            for k, v in blk.items():
                val = v.get("value") or {}
                if val.get("type") == "page":
                    continue
                body.extend(render_block(k, val, blk, link_resolver)[0])

        crumbs = []
        cur = n["parent"]
        while cur:
            crumbs.append(nodes[cur]["title"] or cur)
            cur = nodes[cur]["parent"]
        crumbs.reverse()

        md = [f"# {title}", ""]
        md.append(f"- 来源页面: `{site}/{pid}`")
        md.append(f"- 目录位置: {' > '.join(crumbs) if crumbs else '(根)'} > {title}")
        md.append(f"- 页面 ID: `{pid}`")
        if n["children"]:
            kid_links = []
            for k in n["children"]:
                kt = nodes[k]["title"] or k
                kid_links.append(f"[{kt}]({slug_of[k]}.md)")
            md.append("- 子页面: " + "、".join(kid_links))
        md.append("")
        md.extend(body)
        md.append("")
        text = "\n".join(md)
        path = os.path.join(pages_dir, slug_of[pid] + ".md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

        # 完整性核对：原文出现过的非空文本块是否都进了 Markdown
        md_norm = re.sub(r"\s+", "", text)
        lost = []
        for k, v in blk.items():
            val = v.get("value") or {}
            t = val.get("type")
            if t in ("page", "image", "video", "divider", "row", "column"):
                continue
            raw = ""
            attrs = val.get("attributes") or {}
            for key in ("title", "content", "text", "code"):
                if attrs.get(key):
                    raw = token_plain(attrs[key]) if isinstance(attrs[key], list) else str(attrs[key])
                    break
            raw = raw.strip()
            if raw and re.sub(r"\s+", "", raw) not in md_norm:
                lost.append((k, t, raw[:60]))
        if lost:
            missing_text.append({"page": pid, "title": title, "lost": lost})

        manifest.append({
            "id": pid, "title": title, "depth": n["depth"], "parent": n["parent"],
            "children": n["children"], "url": f"{site}/{pid}",
            "md": f"pages/{slug_of[pid]}.md", "chars": len(text),
            "blocks": len(blk), "breadcrumb": crumbs,
        })
        csv_rows.append({
            "depth": n["depth"], "title": title,
            "breadcrumb": " > ".join(crumbs + [title]),
            "page_id": pid, "url": f"{site}/{pid}",
            "md": f"pages/{slug_of[pid]}.md", "chars": len(text),
            "blocks": len(blk),
        })

    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"root": args.root_id, "site": site, "pages": manifest,
                   "api_stats": STATS, "missing_text": missing_text},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(out, "topics.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
        w.writeheader()
        w.writerows(csv_rows)
    write_index(out, manifest, slug_of)
    write_report(out, manifest, missing_text)

    total = sum(m["chars"] for m in manifest)
    print(f"[done] {len(manifest)} 页 / {total:,} 字符 -> {out}", flush=True)
    print(f"       文本缺失页面 {len(missing_text)} 个", flush=True)


def write_index(out, manifest, slug_of):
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


def write_report(out, manifest, missing_text):
    total = sum(m["chars"] for m in manifest)
    empty = [m for m in manifest if m["chars"] < 150]
    lines = ["# 导出报告", "",
             f"- 页面总数: {len(manifest)}",
             f"- 正文合计: {total:,} 字符",
             f"- API 调用: {json.dumps(STATS, ensure_ascii=False)}",
             "",
             "## 完整性核对", ""]
    if missing_text:
        lines.append(f"有 {len(missing_text)} 个页面存在未进入 Markdown 的文本块：")
        lines.append("")
        for m in missing_text[:50]:
            lines.append(f"### {m['title']} (`{m['page']}`)")
            for kid, t, raw in m["lost"][:10]:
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
