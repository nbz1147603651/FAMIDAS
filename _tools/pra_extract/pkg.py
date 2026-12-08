# -*- coding: utf-8 -*-
import os, zipfile, io, re, warnings
warnings.filterwarnings("ignore")
SRC = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\src"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\out"
L = []
for fn in ["A_0644_251018.xlsm","F_bend_EC2.xlsm","G_crack_EC2_0644.xlsm","B_0337_co0337_0001.xlsm","D_0337_251125_single.xlsm"]:
    p = os.path.join(SRC, fn)
    L.append("="*90); L.append("PKG %s" % fn)
    z = zipfile.ZipFile(p)
    names = z.namelist()
    def cnt(pre):
        return len([n for n in names if n.startswith(pre)])
    L.append("  parts=%d  media=%d charts=%d drawings=%d embeddings=%d externalLinks=%d pivotCache=%d" % (
        len(names), cnt("xl/media/"), cnt("xl/charts/"), cnt("xl/drawings/"), cnt("xl/embeddings/"),
        cnt("xl/externalLinks/"), cnt("xl/pivotCache/")))
    L.append("  vbaProject: %s" % ("YES" if any("vbaProject" in n for n in names) else "NO"))
    L.append("  externalLink parts: %s" % [n for n in names if n.startswith("xl/externalLinks/")][:20])
    L.append("  embeddings: %s" % [n for n in names if n.startswith("xl/embeddings/")][:10])
    L.append("  chart parts: %s" % [n for n in names if n.startswith("xl/charts/chart")][:20])
    L.append("  pivotTables: %s" % [n for n in names if "pivotTable" in n][:10])
    L.append("  connections/externalData: %s" % [n for n in names if "connections" in n or "externalData" in n][:10])
    # any formulas referencing external workbooks? check externalLink rels
    try:
        el = [n for n in names if n.startswith("xl/externalLinks/_rels/")]
        for e in el[:10]:
            t = z.read(e).decode("utf-8", "replace")
            L.append("  REL %s -> %s" % (e, re.findall(r'Target="([^"]+)"', t)))
    except Exception as ex:
        L.append("  el-err %s" % ex)
    # worksheet count / workbook.xml defined names
    try:
        wbx = z.read("xl/workbook.xml").decode("utf-8", "replace")
        dns = re.findall(r'<definedName[^>]*name="([^"]+)"[^>]*>([^<]*)</definedName>', wbx)
        L.append("  workbook.xml definedNames=%d" % len(dns))
        for n, v in dns[:40]:
            L.append("     %s = %s" % (n, v))
        L.append("  sheets: %d" % len(re.findall(r'<sheet ', wbx)))
    except Exception as ex:
        L.append("  wbx-err %s" % ex)
    z.close()
txt = "\n".join(L)
with io.open(os.path.join(OUT,"pkg_inspect.txt"),"w",encoding="utf-8") as fh: fh.write(txt)
print(txt[:200])
print("...written pkg_inspect.txt", len(txt))