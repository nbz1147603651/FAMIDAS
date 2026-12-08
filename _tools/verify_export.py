#!/usr/bin/env python3
"""
verify_export.py — 独立完整性校验（真值只用原始 JSON，不依赖渲染器中间结果）。

[A] 文本覆盖：每个文本块的纯文本，必须能在该页 Markdown 中以「去掉强调标记后」的形式找到
[B] 链接有效：Markdown 内部链接指向真实存在的文件
[C] 索引一致：INDEX / topics.csv / manifest / 磁盘文件数一致
[D] 媒体覆盖：media_map 条目有对应本地文件；页面引用不悬空
[E] 子页覆盖：树中每个页面都被父页面引用
"""
import csv
import json
import os
import re
from collections import Counter

OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "midas-api"))
RAW = os.path.join(OUT, "_raw")
PAGES = os.path.join(OUT, "pages")

man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
pages = man["pages"]

md_files = sorted(f for f in os.listdir(PAGES) if f.endswith(".md"))
print("manifest pages: %d | md files: %d | empty: %d"
      % (len(pages), len(md_files),
         len([f for f in md_files if os.path.getsize(os.path.join(PAGES, f)) == 0])))


def token_plain(tokens):
    if isinstance(tokens, str):
        return tokens
    if not isinstance(tokens, list):
        return ""
    out = []
    for tok in tokens:
        if isinstance(tok, str):
            out.append(tok)
        elif isinstance(tok, (list, tuple)) and tok:
            out.append(str(tok[0]))
    return "".join(out)


def norm(s):
    """归一化：去掉所有 Markdown 语法字符与空白，只保留内容字符。

    两侧（原始文本 / Markdown）用同一规则处理，因此 emphasis、引用符、
    表格分隔符等语法差异不会造成假阳性。
    """
    s = s.replace("<br>", " ").replace("<br/>", " ")
    s = re.sub(r"^\s*>\s*", " ", s, flags=re.M)   # 引用前缀（仅 md 侧出现）
    s = re.sub(r"[*`~_<>|#]", "", s)                # 强调/代码/下划线/管道/井号
    return re.sub(r"\s+", "", s or "")


def deemphasize(md):
    """仅供人工查看：去掉主要 Markdown 标记。"""
    md = md.replace("**", "").replace("~~", "").replace("`", "")
    md = md.replace("<u>", "").replace("</u>", "")
    md = md.replace("<br>", "\n").replace("<br/>", "\n")
    return md


missing_total = 0
pages_with_missing = []
frag_total = 0
for p in pages:
    pid = p["id"]
    rp = os.path.join(RAW, pid + ".json")
    if not os.path.exists(rp):
        pages_with_missing.append((p["title"], pid, [("-", "-", "NO RAW JSON")]))
        continue
    blocks = json.load(open(rp, encoding="utf-8"))
    md = open(os.path.join(OUT, p["md"]), encoding="utf-8").read()
    md_norm = norm(deemphasize(md))
    lost = []
    for k, v in blocks.items():
        val = v.get("value") or {}
        if val.get("page_id") != pid:
            continue
        t = val.get("type")
        if t in ("image", "video", "file", "divider", "row", "column", "page"):
            continue
        attrs = val.get("attributes") or {}
        raw = ""
        for key in ("title", "content", "text", "code"):
            if attrs.get(key):
                raw = token_plain(attrs[key])
                break
        raw = raw.strip()
        if not raw:
            continue
        frag_total += 1
        if norm(raw) not in md_norm:
            lost.append((k, t, raw[:70]))
    if lost:
        missing_total += len(lost)
        pages_with_missing.append((p["title"], pid, lost))

print("\n[A] 文本片段总数: %d | 未覆盖: %d (涉及 %d 页)"
      % (frag_total, missing_total, len(pages_with_missing)))
for title, pid, lost in pages_with_missing[:12]:
    print("     ", title, "|", pid)
    for kid, t, raw in lost[:4]:
        print("        ", kid, t, repr(raw[:60]))

# ---- B. 链接（支持括号嵌套）
LINK_RE = re.compile(r"\]\(((?:[^()]|\([^()]*\))*)\)")
broken = []
total_links = 0
for p in pages:
    md = open(os.path.join(OUT, p["md"]), encoding="utf-8").read()
    for m in LINK_RE.finditer(md):
        tgt = m.group(1).strip()
        if tgt.startswith("http") or tgt.startswith("#"):
            continue
        total_links += 1
        cand = os.path.normpath(os.path.join(PAGES, tgt))
        if not os.path.exists(cand):
            broken.append((p["title"], tgt))
print("\n[B] 内部链接: %d | 失效: %d" % (total_links, len(broken)))
for t, tgt in broken[:12]:
    print("     ", t, "->", tgt)

# ---- C. 索引一致
idx = open(os.path.join(OUT, "INDEX.md"), encoding="utf-8").read()
idx_links = len(re.findall(r"\]\(pages/[^)]+\)", idx))
rows = list(csv.DictReader(open(os.path.join(OUT, "topics.csv"), encoding="utf-8")))
print("\n[C] INDEX %d | topics.csv %d | manifest %d | md %d"
      % (idx_links, len(rows), len(pages), len(md_files)))

# ---- D. 媒体
mm_path = os.path.join(OUT, "_media_map.json")
if os.path.exists(mm_path):
    mm = json.load(open(mm_path, encoding="utf-8"))
    missing_files = [k for k, v in mm.items() if not os.path.exists(os.path.join(OUT, v))]
    media_dir = os.path.join(OUT, "media")
    on_disk = len(os.listdir(media_dir)) if os.path.isdir(media_dir) else 0
    print("\n[D] media_map %d | 本地文件 %d | 映射指向缺失 %d"
          % (len(mm), on_disk, len(missing_files)))
    bad_ref = 0
    for p in pages:
        md = open(os.path.join(OUT, p["md"]), encoding="utf-8").read()
        for m in re.finditer(r"\]\((\.\./media/[^)]+)\)", md):
            if not os.path.exists(os.path.normpath(os.path.join(PAGES, m.group(1)))):
                bad_ref += 1
    print("[D] 页面引用但文件不存在: %d" % bad_ref)

# ---- E. 子页引用
tree = {p["id"]: p for p in pages}
referenced = set()
for p in pages:
    rp = os.path.join(RAW, p["id"] + ".json")
    if not os.path.exists(rp):
        continue
    for k, v in json.load(open(rp, encoding="utf-8")).items():
        if (v.get("value") or {}).get("type") == "page":
            referenced.add(k)
print("\n[E] 树中页面 %d | 被内容引用 %d | 仅在树中 %d | 仅被引用 %d"
      % (len(tree), len(referenced), len(set(tree) - referenced), len(referenced - set(tree))))

print("\n[F] 块类型:", json.dumps(man.get("block_types", {}), ensure_ascii=False))
