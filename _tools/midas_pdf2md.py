# -*- coding: utf-8 -*-
"""
PDF 手册 -> agent 友好的 Markdown（仅抽取文本层，不做 OCR）。

用法: python midas_pdf2md.py <out_dir> <pdf1> [<pdf2> ...]
"""
import os
import re
import sys
import time
import fitz  # PyMuPDF


def pdf_to_md(pdf_path: str, out_dir: str):
    doc = fitz.open(pdf_path)
    name = os.path.splitext(os.path.basename(pdf_path))[0]
    parts = []
    parts.append("# %s" % name)
    parts.append("")
    parts.append("- 来源 PDF: `%s`" % pdf_path)
    parts.append("- 页数: %d" % doc.page_count)
    parts.append("- 转换时间: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    parts.append("- 说明: 仅抽取 PDF 文本层；图形/扫描页可能无文字。")
    parts.append("")

    total = 0
    empty_pages = 0
    for i, page in enumerate(doc, 1):
        txt = page.get_text("text") or ""
        txt = txt.replace("\xa0", " ")
        txt = re.sub(r"[ \t]+", " ", txt)
        lines = [ln.strip() for ln in txt.splitlines()]
        body = "\n".join(ln for ln in lines if ln)
        if not body:
            empty_pages += 1
            parts.append("## 第 %d 页" % i)
            parts.append("")
            parts.append("（本页无文本层）")
            parts.append("")
            continue
        total += len(re.sub(r"\s", "", body))
        parts.append("## 第 %d 页" % i)
        parts.append("")
        parts.append(body)
        parts.append("")

    pages = doc.page_count
    out_path = os.path.join(out_dir, name + ".md")
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(parts))
    doc.close()
    print("[%s] pages=%d empty=%d chars=%d -> %s" % (
        name, pages, empty_pages, total, out_path))


def main():
    out_dir = os.path.abspath(sys.argv[1])
    os.makedirs(out_dir, exist_ok=True)
    for p in sys.argv[2:]:
        pdf_to_md(p, out_dir)


if __name__ == "__main__":
    main()
