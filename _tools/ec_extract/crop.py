# -*- coding: utf-8 -*-
"""Render a PDF page (or clipped region) to PNG for visual formula transcription."""
import fitz, os, sys
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
CROPS = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\crops"
os.makedirs(CROPS, exist_ok=True)
FILES = {
 "EN1990": r"Eurocode 0\BS EN 1990 2002.pdf",
 "EN1990_NA": r"Eurocode 0\NA to BS EN 1990 2002.pdf",
 "EN1991-1-1": r"Eurocode 1\BS EN 1991-1-1 2002.pdf",
 "EN1991-1-3": r"Eurocode 1\BS EN 1991-1-3 2003.pdf",
 "EN1991-1-4": r"Eurocode 1\BS EN 1991-1-4 2005.pdf",
 "EN1991-1-5": r"Eurocode 1\BS EN 1991-1-5 2003.pdf",
 "EN1991-2":  r"Eurocode 1\BS EN 1991-2 2003.pdf",
 "EN1991-4":  r"Eurocode 1\BS EN 1991-4 2006.pdf",
 "EN1992-1-1":r"Eurocode 2\BS EN 1992-1-1 2004.pdf",
 "EN1992-1-1_NA": r"Eurocode 2\NA to BS EN 1992-1-1 2004.pdf",
 "EN1992-2":  r"Eurocode 2\BS EN 1992-2 2005.pdf",
 "EN1992-3":  r"Eurocode 2\BS EN 1992-3 2006.pdf",
 "EN1993-1-1":r"Eurocode 3\BS EN 1993-1-1 2005.pdf",
 "EN1997-1":  r"Eurocode 7\BS EN 1997-1 2004.pdf",
}
def render(key, phys, out, clip=None, zoom=4.0):
    doc = fitz.open(os.path.join(SRC, FILES[key]))
    page = doc[phys-1]
    r = fitz.Rect(*clip) if clip else page.rect
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=r)
    p = os.path.join(CROPS, out if out.endswith(".png") else out+".png")
    pix.save(p); doc.close()
    print(p, pix.width, "x", pix.height)
    return p
if __name__ == "__main__":
    a = sys.argv[1:]
    key, phys, out = a[0], int(a[1]), a[2]
    clip = [float(x) for x in a[3:7]] if len(a)>=7 else None
    zoom = float(a[7]) if len(a)>=8 else 4.0
    render(key, phys, out, clip, zoom)
