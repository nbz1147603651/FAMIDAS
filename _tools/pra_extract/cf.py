# -*- coding: utf-8 -*-
import os, io, warnings
warnings.filterwarnings("ignore")
import openpyxl
SRC = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\src"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\out"
L=[]
def dxfinfo(d):
    if d is None: return "None"
    p=[]
    try:
        if d.font is not None: p.append("font(b=%s,color=%s)" % (d.font.b, getattr(d.font.color,'rgb',None)))
        if d.fill is not None:
            p.append("fill(%s,%s)" % (d.fill.patternType, getattr(d.fill.bgColor,'rgb',None) or getattr(d.fill.fgColor,'rgb',None)))
        if d.border is not None:
            p.append("border(%s)" % ",".join("%s=%s"%(s,getattr(getattr(d.border,s),'color',None) and getattr(d.border,s).color.rgb) for s in ("left","right","top","bottom") if getattr(d.border,s) and getattr(d.border,s).style))
    except Exception as e:
        p.append("dxferr%s"%e)
    return " ".join(p)

wb = openpyxl.load_workbook(os.path.join(SRC,"A_0644_251018.xlsm"), data_only=False, keep_vba=False)
for nm in ["桥墩(新)","5"]:
    ws = wb[nm]
    L.append("="*90); L.append("CF RULES %r" % nm)
    for rng in ws.conditional_formatting:
        for r in rng.rules:
            L.append("  range=%s type=%s op=%s formula=%s dxf=[%s]" % (rng.sqref, r.type, r.operator, r.formula, dxfinfo(r.dxf)))
    L.append("  DATA VALIDATIONS:")
    for dv in ws.data_validations.dataValidation:
        L.append("    type=%s op=%s f1=%r f2=%r sqref=%s" % (dv.type, dv.operator, dv.formula1, dv.formula2, dv.sqref))
wb.close()

wb2 = openpyxl.load_workbook(os.path.join(SRC,"F_bend_EC2.xlsm"), data_only=False, keep_vba=False)
ws = wb2["Rectangular"]
L.append("="*90); L.append("GREEN INPUT SCAN Rectangular (fill FF92D050)")
greens=[]
for row in ws.iter_rows(min_row=60, max_row=100, min_col=60, max_col=80):
    for c in row:
        try:
            if c.fill and c.fill.patternType=="solid" and getattr(c.fill.fgColor,'rgb',None)=="FF92D050":
                greens.append("%s=%s" % (c.coordinate, c.value))
        except Exception: pass
L.append("  EN-half green cells rows60-100 cols BH-CB: %s" % (" | ".join(greens) if greens else "none"))
greens2=[]
for row in ws.iter_rows(min_row=60, max_row=100, min_col=20, max_col=35):
    for c in row:
        try:
            if c.fill and c.fill.patternType=="solid" and getattr(c.fill.fgColor,'rgb',None)=="FF92D050":
                greens2.append("%s=%s" % (c.coordinate, c.value))
        except Exception: pass
L.append("  FR-half green cells rows60-100 cols T-AI: %s" % (" | ".join(greens2) if greens2 else "none"))
wb2.close()
txt="\n".join(L)
io.open(os.path.join(OUT,"cf_styles.txt"),"w",encoding="utf-8").write(txt)
print(txt[:200]); print("... cf_styles.txt", len(txt))