# -*- coding: utf-8 -*-
"""定位若干"名称类"字符串在 BDN 里的具体数据块，判断是构件参数（字段级可恢复）
还是无关流（模板/绘图方案等）。

复用 bdn_v4_probe.iter_blobs / count_in；只读，不写文件。
用法: python _v4_where.py <xxx.bdn>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdn_v4_probe as P  # noqa: E402

TARGETS = [
    "左幅_0", "左幅_1", "右幅_0", "右幅_1",
    "P0", "P1", "现浇", "人群荷载", "单车道荷载",
    "等高通用箱梁1", "薄壁桥台1", "S0",
    "18D15", "C50",
    "薄壁桥台1台帽", "N1@0710-BS", "边界条件1-1", "常规空间砼主梁",
]


def main():
    src = sys.argv[1]
    blobs = list(P.iter_blobs(src))
    print("blobs=%d  total=%.2f MB" % (len(blobs), sum(len(b) for _, b in blobs) / 1048576.0))
    for t in TARGETS:
        total, where = P.count_in(blobs, t)
        print("\n### %-14s 命中 %d" % (t, total))
        for label, n in sorted(where, key=lambda x: -x[1])[:8]:
            print("    %-6d %s" % (n, label))


if __name__ == "__main__":
    main()
