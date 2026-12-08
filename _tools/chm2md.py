# -*- coding: utf-8 -*-
"""把解包后的 CHM（EasyCHM 生成的 Word-HTML）转成 agent 友好的 Markdown/JSON。

输入: _chm_raw/  (7z 解包结果，含 TOC-Created-By-Easy-CHM.HHC)
输出: 方案设计师2026帮助.md / _目录.md / _索引.json / 章节/*.md
"""
import json
import os
import re
import sys
import time
import urllib.parse
from html.parser import HTMLParser

RAW = sys.argv[1]
OUT = sys.argv[2]
HHC = os.path.join(RAW, "TOC-Created-By-Easy-CHM.HHC")

SKIP_DIRS = {"$WWAssociativeLinks", "$WWKeywordLinks"}


# ---------------------------------------------------------------- TOC 解析
def parse_hhc(path):
    """返回 [{depth, title, local}]，depth 从 1 开始。"""
    with open(path, "rb") as f:
        raw = f.read()
    text = raw.decode("gb18030", errors="replace")

    entries = []
    depth = 0
    cur = None
    token_re = re.compile(
        r"<\s*(/?)\s*(UL|LI|OBJECT)\b([^>]*)>|<\s*param\b([^>]*)>",
        re.IGNORECASE,
    )
    for m in token_re.finditer(text):
        param = m.group(4)
        if param is not None:
            if cur is None:
                continue
            nm = re.search(r'name\s*=\s*"([^"]*)"', param, re.IGNORECASE)
            vl = re.search(r'value\s*=\s*"([^"]*)"', param, re.IGNORECASE)
            if not nm or not vl:
                continue
            key = nm.group(1).strip().lower()
            val = vl.group(1)
            if key == "name":
                cur["title"] = val
            elif key == "local":
                cur["local"] = val
            continue
        closing, tag, attrs = m.group(1), (m.group(2) or "").upper(), m.group(3)
        if tag == "UL":
            depth += 0 if closing else 1
        elif tag == "OBJECT":
            if closing:
                if cur is not None:
                    if cur.get("title"):
                        entries.append(cur)
                    cur = None
            else:
                if "text/sitemap" in (attrs or "").lower():
                    cur = {"depth": max(depth, 1), "title": "", "local": ""}
    return entries


# ---------------------------------------------------------------- HTML -> 文本
BLOCK_START = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr",
               "table", "ul", "ol", "dl", "dt", "dd", "blockquote", "hr",
               "form", "fieldset", "center", "pre"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
CELL = {"td", "th"}


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0
        self.images = []
        self.links = []
        self._href = None
        self._link_text = []
        self.title = None
        self._in_title = False

    # -- helpers
    def emit(self, s):
        self.parts.append(s)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = dict((k.lower(), v or "") for k, v in attrs)
        if tag in ("style", "script", "head"):
            if tag == "head":
                self.skip_depth += 1
                self._in_title = "title" in a  # not used; head handled below
            else:
                self.skip_depth += 1
            return
        if tag == "title":
            self._in_title = True
            return
        if tag in ("meta", "link", "base"):
            return
        if tag == "br":
            self.emit("\n")
        elif tag in BLOCK_START:
            self.emit("\n")
        elif tag in CELL:
            self.emit("\t")
        elif tag == "img":
            src = a.get("src", "")
            base = os.path.basename(urllib.parse.unquote(src))
            self.images.append(base)
            self.emit("[图:%s]" % base)
        elif tag == "a":
            self._href = a.get("href", "")
            self._link_text = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("style", "script", "head"):
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if tag == "title":
            self._in_title = False
            return
        if tag == "a":
            if self._href and not self._href.startswith("#"):
                txt = "".join(self._link_text).strip()
                if txt:
                    self.emit(" (链接:%s)" % self._href)
                self.links.append(self._href)
            self._href = None
            self._link_text = []
            return
        if tag in BLOCK_START:
            self.emit("\n")
        elif tag in CELL:
            self.emit("\t")

    def handle_data(self, data):
        if self._in_title:
            self.title = (self.title or "") + data
            return
        if self.skip_depth > 0:
            return
        self.emit(data)
        if self._href is not None:
            self._link_text.append(data)

    def handle_comment(self, data):
        return

    def result(self):
        text = "".join(self.parts)
        text = text.replace("\u00a0", " ").replace("\u3000", " ")
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n[ \t]+", "\n", text)
        text = re.sub(r"[ \t]{2,}", " ", text)
        lines = [ln.strip() for ln in text.split("\n")]
        out = []
        for ln in lines:
            if ln == "" and out and out[-1] == "":
                continue
            out.append(ln)
        while out and out[0] == "":
            out.pop(0)
        while out and out[-1] == "":
            out.pop()
        return "\n".join(out)


def html_to_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    m = re.search(rb'charset\s*=\s*["\']?\s*([\w\-]+)', raw[:4000], re.IGNORECASE)
    enc = "gb18030"
    if m:
        cand = m.group(1).decode("ascii", "ignore").lower()
        if cand in ("utf-8", "utf8"):
            enc = "utf-8"
        elif cand in ("gb2312", "gbk", "gb18030", "big5"):
            enc = "gb18030"
    text = raw.decode(enc, errors="replace")
    p = TextExtractor()
    try:
        p.feed(text)
        p.close()
    except Exception as e:  # 坏页面不阻塞整体导出
        return "", None, [], ["parse-error: %s" % e]
    return p.result(), p.title, p.images, p.links


# ---------------------------------------------------------------- 主流程
def main():
    entries = parse_hhc(HHC)

    # 建立磁盘上的 html 清单（相对路径，斜杠分隔）
    on_disk = {}
    for root, dirs, files in os.walk(RAW):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.endswith(".files")]
        for fn in files:
            if fn.lower().endswith((".html", ".htm")):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, RAW).replace("\\", "/")
                on_disk[rel] = full

    index = []
    used = set()
    for e in entries:
        local = e.get("local") or ""
        local = urllib.parse.unquote(local.split("#")[0])
        rel = local.replace("\\", "/").lstrip("./")
        full = on_disk.get(rel)
        if full is None and rel:
            # 大小写/编码兜底：按 basename 匹配
            base = os.path.basename(rel).lower()
            for k, v in on_disk.items():
                if os.path.basename(k).lower() == base:
                    full, rel = v, k
                    break
        rec = {
            "order": len(index) + 1,
            "depth": e["depth"],
            "title": e["title"].strip(),
            "path": rel if full else "",
            "chars": 0,
            "images": 0,
        }
        if full:
            used.add(rel)
            body, _title, imgs, _links = html_to_text(full)
            rec["chars"] = len(body)
            rec["images"] = len(imgs)
            rec["_body"] = body
        index.append(rec)

    # 未出现在目录中的页面
    extra = []
    for rel in sorted(on_disk):
        if rel in used:
            continue
        body, _t, imgs, _l = html_to_text(on_disk[rel])
        extra.append({
            "order": 0, "depth": 1, "title": os.path.splitext(os.path.basename(rel))[0],
            "path": rel, "chars": len(body), "images": len(imgs), "_body": body,
        })

    # 层级编号
    counters = []
    for rec in index:
        d = rec["depth"]
        while len(counters) < d:
            counters.append(0)
        del counters[d:]
        counters[d - 1] += 1
        rec["no"] = ".".join(str(c) for c in counters)

    os.makedirs(OUT, exist_ok=True)
    chap_dir = os.path.join(OUT, "章节")
    os.makedirs(chap_dir, exist_ok=True)

    total_chars = sum(r["chars"] for r in index) + sum(r["chars"] for r in extra)
    total_imgs = sum(r["images"] for r in index) + sum(r["images"] for r in extra)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")

    head = (
        "# 方案设计师 V2026 帮助文档（文本导出）\n\n"
        "- 来源：`Help\\方案设计师2026帮助.chm`（同豪 桥梁方案设计师 V2026 企业版）\n"
        "- 导出时间：%s\n"
        "- 目录条目：%d；实际页面：%d；未列入目录的页面：%d\n"
        "- 正文字符数：%d；图片占位：%d\n"
        "- 说明：正文中的图片以 `[图:文件名]` 占位，原图保留在解包目录 "
        "`方案设计师2026帮助_raw/` 下的同名目录；\n"
        "  表格以制表符分隔列；页面内标题以 **粗体** 行呈现。\n\n"
        % (stamp, len(index), sum(1 for r in index if r["path"]), len(extra),
           total_chars, total_imgs)
    )

    # ---- 目录文件
    toc_lines = ["# 方案设计师 V2026 帮助 · 目录\n",
                 "共 %d 条。编号即导出文本中的章节号。\n" % len(index)]
    for r in index:
        toc_lines.append("%s- %s %s%s" % (
            "  " * (r["depth"] - 1), r["no"], r["title"],
            ("  (%d字)" % r["chars"]) if r["path"] else "  (无页面)"))
    with open(os.path.join(OUT, "方案设计师2026帮助_目录.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(toc_lines) + "\n")

    # ---- 全文 + 分章节
    full = [head, "## 目录\n"]
    for r in index:
        full.append("%s- %s %s" % ("  " * (r["depth"] - 1), r["no"], r["title"]))
    full.append("\n---\n")

    chapters = {}
    cur_chap = None
    for r in index:
        if r["depth"] == 1:
            cur_chap = r
            chapters[cur_chap["no"]] = [cur_chap["title"], []]
        target = chapters[cur_chap["no"]][1] if cur_chap else full
        block = []
        block.append("\n%s %s %s\n" % ("#" * min(r["depth"] + 1, 6), r["no"], r["title"]))
        if r["path"]:
            block.append("> 文件：`%s` ｜ %d 字 ｜ %d 图\n" % (r["path"], r["chars"], r["images"]))
            if r["_body"]:
                block.append(r["_body"] + "\n")
            else:
                block.append("（页面无可提取正文）\n")
        else:
            block.append("（目录节点，无独立页面）\n")
        seg = "\n".join(block)
        full.append(seg)
        target.append(seg)

    if extra:
        full.append("\n---\n\n## 附录：未列入目录的页面\n")
        for r in extra:
            full.append("\n### %s\n" % r["title"])
            full.append("> 文件：`%s` ｜ %d 字 ｜ %d 图\n" % (r["path"], r["chars"], r["images"]))
            full.append((r["_body"] or "（无可提取正文）") + "\n")

    with open(os.path.join(OUT, "方案设计师2026帮助.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(full))

    for no, (title, segs) in chapters.items():
        safe = re.sub(r'[\\/:*?"<>|]', "_", title).strip()
        fn = "%s_%s.md" % (no, safe)
        with open(os.path.join(chap_dir, fn), "w", encoding="utf-8") as f:
            f.write("# %s %s\n\n" % (no, title))
            f.write("\n".join(segs))

    # ---- JSON 索引（去掉正文，便于程序化检索）
    page_dir = os.path.join(OUT, "页面")
    os.makedirs(page_dir, exist_ok=True)

    def safe_name(s):
        s = re.sub(r'[\\/:*?"<>|]', "_", s).strip()
        return s[:80] if s else "untitled"

    for r in index:
        if not r["path"]:
            continue
        fn = "%s_%s.md" % (r["no"], safe_name(r["title"]))
        with open(os.path.join(page_dir, fn), "w", encoding="utf-8") as f:
            f.write("# %s %s\n\n" % (r["no"], r["title"]))
            f.write("> 文件：`%s` ｜ %d 字 ｜ %d 图\n\n" % (r["path"], r["chars"], r["images"]))
            f.write((r["_body"] or "（页面无可提取正文）") + "\n")
        r["file"] = "页面/" + fn

    for i, r in enumerate(extra, 1):
        fn = "_附录%02d_%s.md" % (i, safe_name(r["title"]))
        with open(os.path.join(page_dir, fn), "w", encoding="utf-8") as f:
            f.write("# 附录 %s\n\n" % r["title"])
            f.write("> 文件：`%s` ｜ %d 字 ｜ %d 图\n\n" % (r["path"], r["chars"], r["images"]))
            f.write((r["_body"] or "（页面无可提取正文）") + "\n")
        r["file"] = "页面/" + fn

    clean = []
    for r in index:
        clean.append({k: v for k, v in r.items() if k != "_body"})
    for r in extra:
        d = {k: v for k, v in r.items() if k != "_body"}
        d["order"] = 0
        d["section"] = "附录"
        clean.append(d)
    with open(os.path.join(OUT, "方案设计师2026帮助_索引.json"), "w", encoding="utf-8") as f:
        json.dump({"source": "Help/方案设计师2026帮助.chm", "exported": stamp,
                   "entries": clean}, f, ensure_ascii=False, indent=1)

    # ---- 给 agent 的使用说明
    readme = (
        "# 方案设计师 V2026 帮助 · 文本导出\n\n"
        "本目录由 `Help\\方案设计师2026帮助.chm` 自动转换，供程序/agent 检索阅读。\n\n"
        "## 文件\n\n"
        "| 文件 | 用途 |\n|---|---|\n"
        "| `方案设计师2026帮助.md` | 全文，按目录层级组织，可直接 grep |\n"
        "| `方案设计师2026帮助_目录.md` | 目录树（521 条），含每页字数，用于定位 |\n"
        "| `方案设计师2026帮助_索引.json` | 结构化索引：编号/标题/原路径/字数/图数/导出文件 |\n"
        "| `页面/*.md` | 每页一个独立小文件，按 `编号_标题.md` 命名，便于精准读取 |\n"
        "| `章节/*.md` | 按 CHM 目录顶层节点合并；该 CHM 只有 2 个顶层节点，故仅 2 个文件，细粒度阅读请用 `页面/` |\n\n"
        "## 约定\n\n"
        "- 正文中的图片以 `[图:文件名]` 占位；原图在 `../方案设计师2026帮助_raw/` 下同名目录。\n"
        "- 表格列以制表符分隔。\n"
        "- 页面内标题以 `**粗体**` 行呈现；Markdown 标题层级只表示目录层级。\n"
        "- 编号与 CHM 目录一致，例如 `2.1.14.10.6.9.17.1.1.1` 对应「总体布置（箱室划分）」。\n\n"
        "## 统计\n\n"
        "- 目录条目 %d，实际页面 %d，未列入目录的页面 %d\n"
        "- 正文字符 %d，图片占位 %d\n"
        "- 导出时间 %s\n"
        % (len(index), sum(1 for r in index if r["path"]), len(extra),
           total_chars, total_imgs, stamp)
    )
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)

    print("entries=%d pages=%d extra=%d chars=%d images=%d" %
          (len(index), sum(1 for r in index if r["path"]), len(extra), total_chars, total_imgs))


if __name__ == "__main__":
    main()
