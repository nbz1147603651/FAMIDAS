# -*- coding: utf-8 -*-
"""
MIDAS 系列 CHM 解包目录 -> agent 友好的 Markdown。

用法:
    python midas_chm2md.py <product_dir> <label> [--chm <源 chm 路径>]

输出（全部写入 product_dir 内部，不触碰源安装目录）:
    <每个 .htm/.html 同名>.md
    INDEX.md          目录树索引（来自 .hhc）
    manifest.json     结构化清单
    topics.csv        便于 grep 的扁平清单
    _report.md        转换与校验报告
"""
import os
import re
import sys
import csv
import json
import time
import urllib.parse
from bs4 import BeautifulSoup, NavigableString, Comment, Tag

# ---------------------------------------------------------------- 解码

CHARSET_RE = re.compile(rb"charset\s*=\s*[\"\']?([A-Za-z0-9_\-]+)", re.I)


def decode_bytes(raw: bytes) -> str:
    m = CHARSET_RE.search(raw[:8000])
    enc = m.group(1).decode("ascii", "ignore").lower() if m else ""
    if enc in ("gb2312", "gbk", "gb18030", "cp936", "ms936"):
        cands = ["gb18030"]
    elif enc in ("", "windows-1252", "iso-8859-1", "latin1", "us-ascii"):
        # 无声明或声明为单字节编码时，中文内容多为 gb18030，先试 utf-8
        cands = ["utf-8", "gb18030", "cp1252"]
    else:
        cands = [enc, "gb18030", "cp1252"]
    for c in cands:
        try:
            return raw.decode(c)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("gb18030", "replace")


def safe_attrs(el):
    a = getattr(el, "attrs", None)
    return a if isinstance(a, dict) else {}


def safe_get(el, key, default=None):
    return safe_attrs(el).get(key, default)


# ---------------------------------------------------------------- 清理

DROP_TAGS = {
    "script", "style", "link", "meta", "noscript", "iframe", "object", "embed",
    "applet", "form", "input", "button", "select", "textarea", "svg", "canvas",
    "head", "title", "base", "map", "area", "audio", "video", "source", "track",
}

# 导航图标（上一页/下一页/上一级），对 agent 无信息量
NAV_IMG_BASENAMES = {
    "prev", "previous", "next", "up", "top", "back", "forward", "home",
    "arrow_left", "arrow_right", "arrow_up", "bullet", "spacer", "blank",
}

BLOCK_TAGS = {
    "p", "div", "section", "article", "center", "blockquote", "pre", "ul", "ol",
    "dl", "table", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "form", "fieldset",
    "address", "figure", "figcaption", "main", "aside", "header", "footer",
    "frameset", "noframes",
}


def norm_text(s: str) -> str:
    s = s.replace("\xa0", " ").replace("\u3000", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return s


def strip_nav(soup: BeautifulSoup) -> None:
    for el in soup.find_all(True):
        cls = " ".join(safe_get(el, "class") or [])
        if re.search(r"prevupnext|pagination|nav_?bar|breadcrumb", cls, re.I):
            el.decompose()
    for img in list(soup.find_all("img")):
        src = (safe_get(img, "src") or "").strip()
        base = os.path.splitext(os.path.basename(urllib.parse.unquote(src)))[0].lower()
        if base in NAV_IMG_BASENAMES:
            a = img.find_parent("a")
            if a is not None:
                a.decompose()
            else:
                img.decompose()
    for a in list(soup.find_all("a")):
        if not safe_get(a, "href") and not a.get_text(strip=True) and not a.find("img"):
            a.decompose()


def clean_soup(soup: BeautifulSoup) -> None:
    for c in soup.find_all(string=lambda t: isinstance(t, Comment)):
        c.extract()
    for t in soup.find_all(list(DROP_TAGS)):
        t.decompose()
    strip_nav(soup)
    keep = {"href", "src", "alt", "title", "colspan", "rowspan", "id"}
    for el in soup.find_all(True):
        attrs = safe_attrs(el)
        for attr in list(attrs):
            if attr.lower() not in keep:
                del attrs[attr]


# ---------------------------------------------------------------- 链接

def rewrite_href(href: str) -> str:
    href = (href or "").strip()
    if not href:
        return ""
    low = href.lower()
    if low.startswith("javascript:") or low.startswith("vbscript:"):
        return ""
    if low.startswith(("http://", "https://", "mailto:", "ftp://")):
        return href
    if "::/" in href:
        href = href.split("::/", 1)[1]
    if href.startswith("#"):
        return href
    path, sep, anchor = href.partition("#")
    path = urllib.parse.unquote(path)
    base, ext = os.path.splitext(path)
    if ext.lower() in (".htm", ".html"):
        path = base + ".md"
    out = urllib.parse.quote(path.replace("\\", "/"), safe="/._-~（）")
    return out + (("#" + anchor) if sep else "")


# ---------------------------------------------------------------- 内联

def inline(node) -> str:
    if isinstance(node, NavigableString):
        return norm_text(str(node))
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()

    if name == "br":
        return "\n"
    if name == "img":
        src = (safe_get(node, "src") or "").strip()
        if not src:
            return ""
        if src.lower().startswith(("http://", "https://", "data:")):
            src_out = src
        else:
            # 括号/空格会让 Markdown 链接截断，这里做最小必要转义
            src_out = urllib.parse.quote(src.replace("\\", "/"), safe="/._-~%（）")
        alt = norm_text(safe_get(node, "alt") or "").strip() or os.path.basename(urllib.parse.unquote(src))
        alt = alt.replace("[", "\\[").replace("]", "\\]")
        return "![%s](%s)" % (alt, src_out)
    if name in ("script", "style"):
        return ""

    inner = "".join(inline(c) for c in node.children)

    if name == "a":
        href = rewrite_href(safe_get(node, "href") or "")
        text = inner.strip()
        if not href:
            return inner
        if not text:
            return ""
        return "[%s](%s)" % (text, href)
    if name in ("strong", "b"):
        t = inner.strip()
        return "**%s**" % t if t else ""
    if name in ("em", "i"):
        t = inner.strip()
        return "*%s*" % t if t else ""
    if name == "code":
        t = inner.strip()
        return "`%s`" % t if t else ""
    if name in ("sup", "sub"):
        return inner
    if name in ("u", "s", "strike", "small", "big", "font", "span", "label",
                "tt", "cite", "abbr", "acronym", "q", "mark", "time",
                "td", "th"):
        return inner
    return inner


def is_block(el) -> bool:
    return isinstance(el, Tag) and el.name.lower() in BLOCK_TAGS


def has_block_children(el: Tag) -> bool:
    for c in el.children:
        if is_block(c):
            return True
    return False


# ---------------------------------------------------------------- 表格

def cell_md(cell: Tag) -> str:
    parts = []
    for c in cell.children:
        if is_block(c):
            blocks = render_blocks(c)
            if blocks:
                parts.append(" ".join(b.replace("\n", " ") for b in blocks))
        else:
            t = inline(c)
            if t.strip():
                parts.append(t.strip())
    txt = " ".join(parts)
    txt = re.sub(r"\s*\n\s*", " <br> ", txt)
    txt = txt.replace("|", "\\|").strip()
    return txt or " "


def table_is_complex(tbl: Tag) -> bool:
    if tbl.find("table") is not None:
        return True
    for cell in tbl.find_all(["td", "th"]):
        for attr in ("colspan", "rowspan"):
            v = (safe_get(cell, attr) or "").strip()
            if v and v not in ("1", "0"):
                return True
    return False


def render_table(tbl: Tag):
    rows = tbl.find_all("tr")
    if not rows:
        return []
    direct = [r.find_all(["td", "th"], recursive=False) for r in rows]
    direct = [r for r in direct if r]
    if not direct:
        return []

    if all(len(r) == 1 for r in direct):
        out = []
        for r in direct:
            out.extend(render_blocks(r[0]))
        return out

    if table_is_complex(tbl):
        html = re.sub(r"\s+", " ", str(tbl))
        return [html]

    ncol = max(len(r) for r in direct)
    lines = []
    header = [cell_md(c) for c in direct[0]] + [" "] * (ncol - len(direct[0]))
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join(["---"] * ncol) + " |")
    for r in direct[1:]:
        cells = [cell_md(c) for c in r] + [" "] * (ncol - len(r))
        lines.append("| " + " | ".join(cells) + " |")
    return ["\n".join(lines)]


# ---------------------------------------------------------------- 块

def render_list(el: Tag, depth: int = 0):
    ordered = el.name.lower() == "ol"
    out = []
    idx = 1
    for li in el.find_all("li", recursive=False):
        sub = []
        txt_parts = []
        for c in li.children:
            if isinstance(c, Tag) and c.name.lower() in ("ul", "ol"):
                sub.append(c)
            elif is_block(c):
                blocks = render_blocks(c)
                if blocks:
                    txt_parts.append(" ".join(b.replace("\n", " ") for b in blocks))
            else:
                t = inline(c)
                if t.strip():
                    txt_parts.append(t.strip())
        body = " ".join(txt_parts).strip()
        marker = ("%d. " % idx) if ordered else "- "
        idx += 1
        if body:
            out.append(("  " * depth) + marker + body)
        for s in sub:
            out.extend(render_list(s, depth + 1))
    return out


def render_block_tag(el: Tag):
    name = el.name.lower()

    if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        lvl = int(name[1])
        txt = inline(el).strip().replace("\n", " ")
        return [("#" * lvl) + " " + txt] if txt else []

    if name == "hr":
        return ["---"]

    if name == "pre":
        txt = el.get_text("\n").replace("\xa0", " ")
        txt = "\n".join(line.rstrip() for line in txt.splitlines())
        if not txt.strip():
            return []
        return ["```\n" + txt.strip("\n") + "\n```"]

    if name in ("ul", "ol"):
        return render_list(el)

    if name == "table":
        return render_table(el)

    if name == "blockquote":
        inner = render_blocks(el)
        if not inner:
            return []
        return ["> " + "\n> ".join(inner)]

    if name == "dl":
        out = []
        for c in el.children:
            if not isinstance(c, Tag):
                continue
            n = c.name.lower()
            if n == "dt":
                t = inline(c).strip()
                if t:
                    out.append("**%s**" % t)
            elif n == "dd":
                t = inline(c).strip()
                if t:
                    out.append("- " + t)
        return out

    if name in ("frameset", "noframes"):
        return []

    if has_block_children(el):
        return render_blocks(el)

    txt = inline(el).strip()
    if not txt:
        return []
    return [txt]


def render_blocks(el):
    out = []
    for c in el.children:
        if isinstance(c, NavigableString):
            t = norm_text(str(c)).strip()
            if t:
                out.append(t)
        elif isinstance(c, Tag):
            if c.name.lower() in DROP_TAGS:
                continue
            if is_block(c):
                out.extend(render_block_tag(c))
            else:
                t = inline(c).strip()
                if t:
                    out.append(t)
    return out


def postprocess(md: str) -> str:
    md = md.replace("****", "**")
    lines = [ln.rstrip() for ln in md.split("\n")]
    out = []
    for ln in lines:
        if ln.strip() in ("", "&nbsp;", "\xa0"):
            if out and out[-1] == "":
                continue
            out.append("")
            continue
        out.append(ln)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")


def fix_image_refs(md: str, page_dir: str) -> str:
    """Word 导出的页面常同时引用 .wmz/.emz 与 .png；CHM 里只留了位图，做后缀回退。"""
    def repl(m):
        alt, src = m.group(1), m.group(2)
        low = src.lower()
        if low.startswith(("http://", "https://", "data:")):
            return m.group(0)
        target = os.path.join(page_dir, urllib.parse.unquote(src.split("#")[0]))
        if os.path.exists(target):
            return m.group(0)
        stem, ext = os.path.splitext(src)
        for alt_ext in (".png", ".jpg", ".jpeg", ".gif", ".bmp"):
            cand = os.path.join(page_dir, urllib.parse.unquote(stem + alt_ext))
            if os.path.exists(cand):
                return "![%s](%s)" % (alt, stem + alt_ext)
        return m.group(0)
    return IMG_RE.sub(repl, md)


# ---------------------------------------------------------------- 页面转换

def page_title(soup: BeautifulSoup, fallback: str) -> str:
    t = soup.find("title")
    if t and t.get_text(strip=True):
        return norm_text(t.get_text()).strip()
    for h in ("h1", "h2", "h3"):
        el = soup.find(h)
        if el and el.get_text(strip=True):
            return norm_text(el.get_text()).strip()
    return fallback


def convert_page(path: str):
    raw = open(path, "rb").read()
    html = decode_bytes(raw)
    soup = BeautifulSoup(html, "lxml")

    title = page_title(soup, os.path.splitext(os.path.basename(path))[0])

    frames = []
    fs = soup.find("frameset")
    if fs is not None:
        for fr in fs.find_all("frame"):
            src = (safe_get(fr, "src") or "").strip()
            if src:
                frames.append(src)

    body = soup.body or soup
    clean_soup(body)
    blocks = render_blocks(body)
    # 标题已作为文件头，丢掉与之重复的首个正文标题
    if blocks:
        first = blocks[0].lstrip("#").strip()
        if blocks[0].startswith("#") and first and first == title.strip():
            blocks = blocks[1:]
    md_body = postprocess("\n\n".join(blocks))
    md_body = fix_image_refs(md_body, os.path.dirname(path))

    if frames:
        extra = "\n".join("- `%s`" % f for f in frames)
        md_body = (md_body + "\n\n## 框架页目标\n\n" + extra).strip()

    imgs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", md_body)
    links = re.findall(r"(?<!!)\[[^\]]*\]\(([^)]+)\)", md_body)
    return {
        "title": title,
        "md": md_body,
        "images": imgs,
        "links": links,
        "chars": len(re.sub(r"\s", "", md_body)),
    }


# ---------------------------------------------------------------- HHC 目录

def parse_hhc(path: str):
    html = decode_bytes(open(path, "rb").read())
    soup = BeautifulSoup(html, "lxml")
    entries = []

    def params_of(obj: Tag):
        d = {}
        for p in obj.find_all("param"):
            k = (safe_get(p, "name") or "").strip().lower()
            v = safe_get(p, "value")
            if k and v is not None:
                d[k] = v
        return d

    def walk(ul: Tag, depth: int):
        for li in ul.find_all("li", recursive=False):
            obj = li.find("object")
            if obj is not None:
                p = params_of(obj)
                name = norm_text(p.get("name", "")).strip()
                local = (p.get("local") or "").strip()
                merge = (p.get("merge") or "").strip()
                if name or local:
                    entries.append({
                        "title": name,
                        "url": local,
                        "merge": merge,
                        "depth": depth,
                    })
            child = li.find("ul", recursive=False)
            if child is not None:
                walk(child, depth + 1)

    for ul in soup.find_all("ul"):
        if ul.find_parent("ul") is None:
            walk(ul, 0)
    return entries


def norm_url(u: str):
    if not u:
        return "", ""
    if "::/" in u:
        u = u.split("::/", 1)[1]
    u = u.strip()
    path, sep, anchor = u.partition("#")
    path = urllib.parse.unquote(path).replace("\\", "/")
    return path, (anchor if sep else "")


# ---------------------------------------------------------------- 主流程

def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    prod_dir = os.path.abspath(sys.argv[1])
    label = sys.argv[2]
    src_chm = ""
    if "--chm" in sys.argv:
        src_chm = sys.argv[sys.argv.index("--chm") + 1]

    t0 = time.time()
    htm_files = []
    for root, _dirs, files in os.walk(prod_dir):
        for f in files:
            if f.lower().endswith((".htm", ".html")):
                htm_files.append(os.path.join(root, f))
    htm_files.sort()

    pages = {}
    md_written = 0
    for p in htm_files:
        rel = os.path.relpath(p, prod_dir).replace("\\", "/")
        try:
            info = convert_page(p)
        except Exception as e:  # noqa
            info = {"title": os.path.basename(p), "md": "（转换失败：%s）" % e,
                    "images": [], "links": [], "chars": 0, "error": str(e)}
        md_path = os.path.splitext(p)[0] + ".md"
        pages[rel] = dict(info, md_rel=os.path.relpath(md_path, prod_dir).replace("\\", "/"),
                          src_rel=rel, abs_md=md_path)
        md_written += 1

    hhc_files = [f for f in os.listdir(prod_dir) if f.lower().endswith(".hhc")]
    toc = []
    if hhc_files:
        toc = parse_hhc(os.path.join(prod_dir, hhc_files[0]))

    used = set()
    toc_rows = []
    for e in toc:
        path, anchor = norm_url(e["url"])
        row = {"title": e["title"], "depth": e["depth"], "url": e["url"],
               "anchor": anchor, "md": "", "src": path, "merge": e["merge"]}
        if path:
            if path in pages:
                row["md"] = pages[path]["md_rel"]
                used.add(path)
            else:
                low = path.lower()
                for k in pages:
                    if k.lower() == low:
                        row["md"] = pages[k]["md_rel"]
                        used.add(k)
                        break
        toc_rows.append(row)

    stack = []
    for row in toc_rows:
        d = row["depth"]
        stack = stack[:d]
        stack.append(row["title"] or "(未命名)")
        row["breadcrumb"] = " > ".join(stack)

    for rel, info in pages.items():
        head = ["# %s" % (info["title"] or os.path.basename(rel)), ""]
        head.append("- 来源页面: `%s`" % rel)
        bc = None
        for row in toc_rows:
            if row["md"] == info["md_rel"]:
                bc = row["breadcrumb"]
                break
        if bc:
            head.append("- 目录位置: %s" % bc)
        head.append("")
        text = "\n".join(head) + (info["md"] or "（本页无正文）") + "\n"
        with open(info["abs_md"], "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    broken_links = []
    broken_imgs = []
    for rel, info in pages.items():
        base_dir = os.path.dirname(info["abs_md"])
        for l in info["links"]:
            if re.match(r"^[a-z]+://", l) or l.startswith("#") or l.startswith("mailto:"):
                continue
            target = urllib.parse.unquote(l.split("#")[0])
            if not target:
                continue
            if not os.path.exists(os.path.join(base_dir, target)):
                broken_links.append((rel, l))
        for im in info["images"]:
            target = urllib.parse.unquote(im.split("#")[0])
            if target.lower().startswith(("http://", "https://", "data:")):
                continue
            if not os.path.exists(os.path.join(base_dir, target)):
                broken_imgs.append((rel, im))

    total_chars = sum(p["chars"] for p in pages.values())
    total_imgs = sum(len(p["images"]) for p in pages.values())
    lines = []
    lines.append("# %s · 目录索引" % label)
    lines.append("")
    if src_chm:
        lines.append("- 来源 CHM: `%s`" % src_chm)
    lines.append("- 页面文件: %d 个（每页一个 `.md`，与原 `.htm` 同目录同名）" % len(pages))
    lines.append("- 目录条目: %d 条" % len(toc_rows))
    lines.append("- 正文净字数: %d" % total_chars)
    lines.append("- 图片引用: %d 处（相对路径，指向解包出的原图）" % total_imgs)
    lines.append("- 转换时间: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    lines.append("")
    lines.append("## 目录")
    lines.append("")
    for row in toc_rows:
        indent = "  " * row["depth"]
        title = row["title"] or "(未命名)"
        if row["md"]:
            lines.append("%s- [%s](%s)" % (indent, title,
                                          urllib.parse.quote(row["md"], safe="/._-~（）")))
        elif row["merge"]:
            lines.append("%s- %s （外部合并项: `%s`）" % (indent, title, row["merge"]))
        else:
            lines.append("%s- %s （无对应页面: `%s`）" % (indent, title, row["url"]))
    extra = sorted(k for k in pages if k not in used)
    if extra:
        lines.append("")
        lines.append("## 未列入目录的页面（%d）" % len(extra))
        lines.append("")
        for k in extra:
            lines.append("- [%s](%s) — `%s`" % (
                pages[k]["title"] or k,
                urllib.parse.quote(pages[k]["md_rel"], safe="/._-~（）"), k))
    lines.append("")
    with open(os.path.join(prod_dir, "INDEX.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))

    manifest = {
        "label": label,
        "source_chm": src_chm,
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "page_count": len(pages),
        "toc_count": len(toc_rows),
        "chars": total_chars,
        "pages": [
            {
                "src": rel,
                "md": info["md_rel"],
                "title": info["title"],
                "chars": info["chars"],
                "images": len(info["images"]),
                "in_toc": rel in used,
            }
            for rel, info in sorted(pages.items())
        ],
        "toc": toc_rows,
    }
    with open(os.path.join(prod_dir, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(prod_dir, "topics.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["depth", "title", "breadcrumb", "md", "src", "chars"])
        for row in toc_rows:
            chars = pages[row["src"]]["chars"] if row["src"] in pages else ""
            w.writerow([row["depth"], row["title"], row.get("breadcrumb", ""),
                        row["md"], row["src"], chars])

    rep = []
    rep.append("# %s · 转换报告" % label)
    rep.append("")
    rep.append("- 扫描 HTML: %d" % len(htm_files))
    rep.append("- 生成 MD: %d" % md_written)
    rep.append("- 目录条目: %d（其中无对应页面 %d）" % (
        len(toc_rows), sum(1 for r in toc_rows if not r["md"] and not r["merge"])))
    rep.append("- 未列入目录的页面: %d" % len(extra))
    rep.append("- 失效内部链接: %d" % len(broken_links))
    rep.append("- 失效图片引用: %d" % len(broken_imgs))
    rep.append("- 耗时: %.1fs" % (time.time() - t0))
    rep.append("")
    if broken_links:
        rep.append("## 失效链接（前 40）")
        rep.append("")
        for rel, l in broken_links[:40]:
            rep.append("- `%s` -> `%s`" % (rel, l))
        rep.append("")
    if broken_imgs:
        rep.append("## 失效图片（前 40）")
        rep.append("")
        for rel, l in broken_imgs[:40]:
            rep.append("- `%s` -> `%s`" % (rel, l))
        rep.append("")
    with open(os.path.join(prod_dir, "_report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(rep))

    print("[%s] html=%d md=%d toc=%d chars=%d brokenLinks=%d brokenImgs=%d %.1fs" % (
        label, len(htm_files), md_written, len(toc_rows), total_chars,
        len(broken_links), len(broken_imgs), time.time() - t0))


if __name__ == "__main__":
    main()
