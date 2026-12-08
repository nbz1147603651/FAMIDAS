# -*- coding: utf-8 -*-
"""Style / layout / print-setup forensics (read-only)."""
import os, io, warnings, json
warnings.filterwarnings("ignore")
import openpyxl
from openpyxl.utils import get_column_letter

SRC = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\src"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\pra_extract\out"

def col(rgb):
    if rgb is None: return None
    try:
        if rgb.type == 'rgb': return rgb.rgb
        if rgb.type == 'theme': return "theme:%s+tint%s" % (rgb.theme, getattr(rgb,'tint',None))
        if rgb.type == 'indexed': return "indexed:%s" % rgb.indexed
        return rgb.type
    except Exception:
        return str(rgb)

def cellinfo(ws, coord):
    try:
        c = ws[coord]
    except Exception as e:
        return "  %s -> ERR %s" % (coord, e)
    f = c.font; fill = c.fill; b = c.border
    try:
        bstr = ",".join("%s=%s" % (s, getattr(b, s).style) for s in ("left","right","top","bottom") if getattr(b,s) and getattr(b,s).style)
    except Exception:
        bstr = "?"
    return "  %-6s numfmt=%-22s font=(%s,%s,b=%s,i=%s,color=%s) fill=(%s,%s) border=[%s] align=(%s,%s,%s)" % (
        coord, c.number_format[:22], f.name, f.size, f.bold, f.italic, col(f.color),
        fill.patternType, col(fill.fgColor) if fill.patternType else None, bstr,
        c.alignment.horizontal, c.alignment.vertical, c.alignment.wrapText)

def sheetinfo(wb, name, sample_coords):
    L = []
    ws = wb[name]
    L.append("="*100); L.append("SHEET %r" % name)
    sv = ws.sheet_view
    L.append("  view: showGridLines=%s zoom=%s tabSelected=%s" % (sv.showGridLines, sv.zoomScale, sv.tabSelected))
    ps = ws.page_setup
    L.append("  page_setup: orientation=%s paperSize=%s scale=%s fitToWidth=%s fitToHeight=%s" % (
        ps.orientation, ps.paperSize, ps.scale, ps.fitToWidth, ps.fitToHeight))
    L.append("  sheetPr.pageSetUpPr.fitToPage=%s autoPageBreaks=%s" % (
        getattr(ws.sheet_properties.pageSetUpPr, "fitToPage", None), ws.sheet_properties.pageSetUpPr.autoPageBreaks if ws.sheet_properties.pageSetUpPr else None))
    L.append("  margins: L=%s R=%s T=%s B=%s H=%s F=%s" % (ws.page_margins.left, ws.page_margins.right,
        ws.page_margins.top, ws.page_margins.bottom, ws.page_margins.header, ws.page_margins.footer))
    try:
        hf = ws.HeaderFooter
        L.append("  oddHeader: %r" % (hf.oddHeader.center.text if hf.oddHeader.center.text else hf.oddHeader.left.text))
        L.append("  oddFooter: L=%r C=%r R=%r" % (hf.oddFooter.left.text, hf.oddFooter.center.text, hf.oddFooter.right.text))
    except Exception as e:
        L.append("  hf err %s" % e)
    L.append("  print_area=%r  print_titles_rows=%r cols=%r" % (ws.print_area, ws.print_title_rows, ws.print_title_cols))
    L.append("  freeze_panes=%s  auto_filter=%r" % (ws.freeze_panes, ws.auto_filter.ref))
    L.append("  merged_cells: %d (first 12: %s)" % (len(ws.merged_cells.ranges), [str(r) for r in list(ws.merged_cells.ranges)[:12]]))
    L.append("  conditional_formatting: %d  data_validations: %d" % (len(list(ws.conditional_formatting)), len(ws.data_validations.dataValidation)))
    L.append("  charts: %d  images: %d" % (len(getattr(ws,"_charts",[])), len(getattr(ws,"_images",[]))))
    for ch in getattr(ws, "_charts", [])[:8]:
        try:
            t = type(ch).__name__
            ser = []
            for s in getattr(ch, "series", [])[:4]:
                ref = None
                for attr in ("val","cat","xVal","yVal"):
                    o = getattr(s, attr, None)
                    if o is not None:
                        ref = "%s=%s" % (attr, getattr(getattr(o,'numRef',None),'f',None) or getattr(getattr(o,'strRef',None),'f',None) or o)
                        break
                ser.append(ref)
            L.append("    CHART %s title=%r series=%s" % (t, (ch.title is not None), ser))
        except Exception as e:
            L.append("    chart err %s" % e)
    # column widths
    cw = []
    for k, cd in sorted(ws.column_dimensions.items()):
        if cd.width:
            cw.append("%s=%.2f" % (k, cd.width))
    L.append("  col widths (%d): %s" % (len(cw), " ".join(cw[:90])))
    rh = []
    for k, rd in sorted(ws.row_dimensions.items()):
        if rd.height:
            rh.append("%s=%.1f" % (k, rd.height))
    L.append("  custom row heights (%d): %s" % (len(rh), " ".join(rh[:40])))
    L.append("  sample cells:")
    for co in sample_coords:
        L.append(cellinfo(ws, co))
    return "\n".join(L)

def run(fname, sheets):
    path = os.path.join(SRC, fname)
    wb = openpyxl.load_workbook(path, data_only=False, keep_vba=False)
    L = ["### STYLE FORENSICS %s" % fname]
    for name, coords in sheets:
        try:
            L.append(sheetinfo(wb, name, coords))
        except Exception as e:
            import traceback; L.append("SHEET %r ERR %s\n%s" % (name, e, traceback.format_exc()))
    wb.close()
    return "\n".join(L)

if __name__ == "__main__":
    out = []
    out.append(run("F_bend_EC2.xlsm", [("Rectangular", ["F4","H4","F5","F58","I67","V67","Z67","BF67","BF68","Z68","AH71","BF77","F5","AQ5","AO5","AF148","AH148","BY169","CA169","CS169","CV169"])]))
    out.append(run("A_0644_251018.xlsm", [
        ("Cover calcul", ["A1","C3","B14","B16","B18","B20","B35","C37"]),
        ("桥墩(新)", ["F4","H4","AO4","AQ4","F58","I73","V73","X73","AU73","BE73","BF74","V75","F128","H128","E190","M190","G193","BW193","BV193"]),
        ("5", ["F1","F4","F12","G12","R21","BV23"]),
    ]))
    txt = "\n".join(out)
    with io.open(os.path.join(OUT, "styles.txt"), "w", encoding="utf-8") as fh:
        fh.write(txt)
    print("wrote styles.txt", len(txt))