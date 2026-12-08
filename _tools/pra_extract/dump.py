# -*- coding: utf-8 -*-
"""Dump formulas + cached values for a sheet range. Usage: dump.py <file> <sheet> <r1> <r2> [c1] [c2] [outfile]"""
import sys, os, io, warnings, zipfile, re
warnings.filterwarnings("ignore")
import openpyxl
from openpyxl.utils import get_column_letter

SRC = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\src"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\out"

def dump(fname, sheet, r1, r2, c1=1, c2=200, outfile=None, only_nonempty=True):
    path = os.path.join(SRC, fname)
    wbf = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_vba=True)
    wbv = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_vba=True)
    L = []
    L.append("### FILE=%s SHEET=%r rows %d-%d cols %d-%d" % (fname, sheet, r1, r2, c1, c2))
    try:
        wsf = wbf[sheet]
        wsv = wbv[sheet]
    except KeyError:
        L.append("SHEET NOT FOUND. available=%s" % wbf.sheetnames)
        return "\n".join(L)
    vf = list(wsf.iter_rows(min_row=r1, max_row=r2, min_col=c1, max_col=c2))
    vv = list(wsv.iter_rows(min_row=r1, max_row=r2, min_col=c1, max_col=c2))
    for ri, (rowf, rowv) in enumerate(zip(vf, vv)):
        rn = r1 + ri
        for ci, (cf, cv) in enumerate(zip(rowf, rowv)):
            f = cf.value
            v = cv.value
            if f is None and v is None:
                continue
            coord = "%s%d" % (get_column_letter(c1 + ci), rn)
            fs = "" if f is None else str(f)
            fs = fs.replace("\n", " \\n ")
            if len(fs) > 400:
                fs = fs[:400] + " ...~TRUNC"
            vs = "" if v is None else str(v)
            if len(vs) > 120:
                vs = vs[:120] + "~"
            if isinstance(f, str) and f.startswith("="):
                L.append("%-6s F: %s   ||V: %s" % (coord, fs, vs))
            else:
                L.append("%-6s V: %s" % (coord, vs))
    wbf.close(); wbv.close()
    txt = "\n".join(L)
    if outfile:
        with io.open(os.path.join(OUT, outfile), "w", encoding="utf-8") as fh:
            fh.write(txt)
        print("wrote", outfile, len(txt))
    else:
        print(txt)
    return txt

if __name__ == "__main__":
    a = sys.argv[1:]
    fn = a[0]; sh = a[1]; r1 = int(a[2]); r2 = int(a[3])
    c1 = int(a[4]) if len(a) > 4 else 1
    c2 = int(a[5]) if len(a) > 5 else 200
    of = a[6] if len(a) > 6 else None
    dump(fn, sh, r1, r2, c1, c2, of)