# -*- coding: utf-8 -*-
"""Keyword index over all sheets: find formulas/labels matching a regex, plus structural map."""
import sys, os, io, re, warnings
warnings.filterwarnings("ignore")
import openpyxl
from openpyxl.utils import get_column_letter

SRC = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\src"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\out"

def index(fname, pattern, sheets=None, maxhits=4000):
    path = os.path.join(SRC, fname)
    wbf = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_vba=True)
    wbv = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_vba=True)
    rx = re.compile(pattern, re.I)
    L = ["### INDEX %s pattern=%r" % (fname, pattern)]
    names = sheets if sheets else wbf.sheetnames
    n = 0
    for sn in names:
        wsf = wbf[sn]; wsv = wbv[sn]
        try:
            vf = wsf.iter_rows()
            vv = wsv.iter_rows()
        except Exception as e:
            L.append("SHEET %r err %s" % (sn, e)); continue
        cnt = 0
        for rowf, rowv in zip(vf, vv):
            for cf, cv in zip(rowf, rowv):
                f = cf.value
                if not isinstance(f, str):
                    continue
                if rx.search(f):
                    v = cv.value
                    vs = "" if v is None else str(v)
                    if len(vs) > 90: vs = vs[:90] + "~"
                    fs = f.replace("\n", " \\n ")
                    if len(fs) > 320: fs = fs[:320] + "~T"
                    L.append("[%s] %s%d F: %s  ||V: %s" % (sn, get_column_letter(cf.column), cf.row, fs, vs))
                    cnt += 1; n += 1
                    if n >= maxhits:
                        L.append("...truncated"); wbf.close(); wbv.close(); return "\n".join(L)
            if cnt > 400:
                L.append("   ...(sheet %r capped)" % sn)
                break
    wbf.close(); wbv.close()
    return "\n".join(L)

if __name__ == "__main__":
    fn = sys.argv[1]; pat = sys.argv[2]; of = sys.argv[3]
    shs = sys.argv[4].split("|") if len(sys.argv) > 4 and sys.argv[4] else None
    txt = index(fn, pat, shs)
    with io.open(os.path.join(OUT, of), "w", encoding="utf-8") as fh:
        fh.write(txt)
    print("wrote", of, len(txt))