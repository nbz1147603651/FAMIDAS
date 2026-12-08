# -*- coding: utf-8 -*-
import os, io, warnings
warnings.filterwarnings("ignore")
import openpyxl
SRC = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\src"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\out"
L=[]
for fn in ["B_0337_co0337_0001.xlsm","C_0337_251025.xlsm","D_0337_251125_single.xlsm","E_0337_251229_single.xlsm"]:
    p=os.path.join(SRC,fn)
    wb=openpyxl.load_workbook(p, read_only=True, data_only=False, keep_vba=True)
    L.append("="*90); L.append("%s  sheets=%d" % (fn, len(wb.sheetnames)))
    for i,sn in enumerate(wb.sheetnames):
        ws=wb[sn]
        L.append("  [%02d] %-34r dim=%-14s state=%s" % (i, sn, ws.calculate_dimension(), ws.sheet_state))
    wb.close()
txt="\n".join(L)
io.open(os.path.join(OUT,"sheets_0337.txt"),"w",encoding="utf-8").write(txt)
print(txt)