#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_patch_ledger.py — 【一次性补丁脚本，已用完并停用】

它曾把「语料台账」里的硬编码数字改成运行时实测值。该改动**已并入**
`_tools\\build_knowledge.py` 本身，所以本脚本不再有任何作用。

保留它只是为了留个记录：不要重复运行（不是幂等的，重复执行会破坏脚本）。
重新生成本层全部产物请运行：
    python -u D:\\VScode_mac\\FAMIDAS\\_tools\\build_knowledge.py
"""
import sys


def main():
    sys.stderr.write(
        "[_patch_ledger.py] 一次性补丁脚本，已用完停用（不写任何文件）。\n"
        "                    现行实现见 _tools\\build_knowledge.py。\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
