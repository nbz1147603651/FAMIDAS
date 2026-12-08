#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_taxonomy.py — 【已停用：不会写任何文件】

原始版本：建立跨语料的统一主题体系（能力域 → 主题 → 各语料页面）。

现行版本：`_tools\\build_knowledge.py`
  · 三档分层加权（意图级/领域级/泛化级）+ 词边界匹配，比本脚本的简单关键词打分准确得多
  · 真实路径映射 + 百分号编码 + 链接可达性断言 + 编码自检
  · 接入「架构分析」语料，产出产品能力矩阵、语料台账、动态校验数字
  · 零命中页面单独进「未归类.md」，不硬塞给任何能力域

停用原因：
  1. 本脚本以 "w" 模式打开 `MIDAS知识总纲\\主题映射.csv`，运行会**截断现行产物**；
  2. 它读取的 `_all_rows.json` 字段已变更，直接运行会在写盘中途抛错，留下半个文件。

因此本脚本现在只打印一行提示后退出，不做任何 I/O。
如需重新生成本层全部产物，请运行：
    python -u D:\\VScode_mac\\FAMIDAS\\_tools\\build_knowledge.py
"""
import sys


def main():
    sys.stderr.write(
        "[build_taxonomy.py] 已停用：现行实现见 _tools\\build_knowledge.py。\n"
        "                  本脚本为保护现行产物（主题映射.csv 等）不再写任何文件。\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
