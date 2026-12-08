# -*- coding: utf-8 -*-
"""Global sheet overview of PRA calculation-report workbooks (read-only)."""
import os, sys, warnings, io, traceback
warnings.filterwarnings("ignore")
import openpyxl

SRC = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\src"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\out"

FILES = [
    ("A_0644_251018", "A_0644_251018.xlsm"),
    ("B_0337_co0337_0001", "B_0337_co0337_0001.xlsm"),
    ("C_0337_251025", "C_0337_251025.xlsm"),
    ("D_0337_251125_single", "D_0337_251125_single.xlsm"),
    ("E_0337_251229_single", "E_0337_251229_single.xlsm"),
    ("F_bend_EC2", "F_bend_EC2.xlsm"),
    ("G_crack_EC2_0644", "G_crack_EC2_0644.xlsm"),
]

def dump_overview(tag, fname):
    path = os.path.join(SRC, fname)
    L = []
    L.append("=" * 100)
    L.append("FILE %s :: %s" % (tag, fname))
    L.append("size_bytes=%d" % os.path.getsize(path))
    wb = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_vba=True)
    L.append("sheet_count=%d" % len(wb.sheetnames))
    for i, sn in enumerate(wb.sheetnames):
        ws = wb[sn]
        try:
            dim = ws.calculate_dimension()
        except Exception as e:
            dim = "ERR:%s" % e
        L.append("-" * 90)
        L.append("[%02d] SHEET %r dim=%s max_row=%s max_col=%s state=%s" % (
            i, sn, dim, getattr(ws, "max_row", None), getattr(ws, "max_column", None),
            getattr(ws, "sheet_state", "?")))
        shown = 0
        try:
            for r_i, row in enumerate(ws.iter_rows(min_row=1, max_row=60, max_col=14), start=1):
                vals = []
                for c in row:
                    v = c.value
                    if v is None:
                        vals.append("")
                    else:
                        s = str(v)
                        if len(s) > 70:
                            s = s[:70] + "~"
                        vals.append(s)
                if any(v != "" for v in vals):
                    L.append("   r%-3d | %s" % (r_i, " | ".join(vals)))
                    shown += 1
                    if shown >= 12:
                        break
        except Exception as e:
            L.append("   iter-err %s" % e)
    L.append("-" * 90)
    L.append("DEFINED NAMES:")
    try:
        dn = wb.defined_names
        names = list(dn.keys()) if hasattr(dn, "keys") else [d.name for d in dn.definedName]
        L.append("  count=%d" % len(names))
        for n in names[:500]:
            try:
                v = dn[n].value
            except Exception:
                v = "?"
            L.append("   %s = %s" % (n, v))
    except Exception as e:
        L.append("  dn-err %s" % e)
    wb.close()
    return "\n".join(L)

if __name__ == "__main__":
    targets = sys.argv[1:] or [t for t, _ in FILES]
    for tag, fname in FILES:
        if tag not in targets:
            continue
        outp = os.path.join(OUT, "overview_%s.txt" % tag)
        try:
            txt = dump_overview(tag, fname)
        except Exception as e:
            txt = "FATAL %s\n%s" % (e, traceback.format_exc())
        with io.open(outp, "w", encoding="utf-8") as fh:
            fh.write(txt)
        print("wrote", outp, len(txt))