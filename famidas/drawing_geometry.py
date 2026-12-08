"""Read dimensioned section boundaries and setting-out tables from Designer DXFs."""
import hashlib
import math
import re
from collections import defaultdict
from pathlib import Path

from .geometry import polygon_properties

CHAINAGE = re.compile(r"K(\d+)\+(\d+(?:\.\d+)?)", re.I)


def _section_rings(space, provenance, side):
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    lines = []
    for e in space.query('LINE[layer=="结构轮廓"]'):
        vertices = [(round(pt.x,3),round(pt.y,3)) for pt in (e.dxf.start,e.dxf.end)]
        if vertices[0] != vertices[1]:
            lines.append(LineString(vertices))
    polygons = [p for p in polygonize(unary_union(lines)) if p.interiors]
    sections = []
    for text in space.query("TEXT"):
        label = text.dxf.text.strip()
        if not re.fullmatch(r"([A-Z])-\1",label):
            continue
        tx,ty,_ = text.dxf.insert
        candidates = []
        for polygon in polygons:
            x0,y0,x1,y1 = polygon.bounds
            height = y1-y0
            # A section title must sit above and within exactly one closed box.
            if x0 < tx < x1 and 0 < ty-y1 < 1.5*height and x1-x0 > height:
                candidates.append(polygon)
        if len(candidates) != 1:
            continue
        poly = candidates[0]
        x0,y0,x1,y1 = poly.bounds
        def coordinates(ring):
            return [[(x-(x0+x1)/2)/1000,(y-y1)/1000] for x,y in list(ring.coords)[:-1]]
        rings=[{"hole":False,"points":coordinates(poly.exterior)}]
        rings.extend({"hole":True,"points":coordinates(h)} for h in poly.interiors)
        sections.append(dict(name=side+" · "+label,member=side,section_label=label,
                             type="polygon",width_m=(x1-x0)/1000,height_m=(y1-y0)/1000,
                             rings=rings,source=provenance,source_layer="结构轮廓",
                             title_handle=text.dxf.handle,origin_drawing_mm=[(x0+x1)/2,y1],
                             scope="图示横截面，仅在标注位置适用。局部 y 向图右，z 向上。高度为轮廓包围盒。",
                             **polygon_properties(rings)))
    return sections


def _survey(space, provenance, side):
    by_height=defaultdict(list)
    for entity in space.query("TEXT"):
        x,y,_=entity.dxf.insert
        by_height[round(y,0)].append((x,entity.dxf.text.strip()))
    rows=[]
    for key,entries in by_height.items():
        labels=sorted(entries)
        stations=[(x,CHAINAGE.fullmatch(t),t) for x,t in labels if CHAINAGE.fullmatch(t)]
        if len(stations)!=1:
            continue
        x0,chain,label=stations[0]
        # Verify the column headings over this table before interpreting triples.
        headers=[sorted(v) for h,v in by_height.items() if h>key and sum("坐标X(m)" in s for _,s in v)>=1]
        if not headers:
            continue
        header=min(headers,key=lambda values:abs(values[0][0]-x0))
        coord_heads=[s.replace(" ","") for _,s in header if any(a in s for a in ("坐标","高程"))]
        n=len(coord_heads)//3
        if not n or n>26 or coord_heads!=["坐标X(m)","坐标Y(m)","高程H(m)"]*n:
            continue
        # Verify the point labels on the higher merged header row as well.
        letters=[chr(65+i) for i in range(n)]
        if not any([s for _,s in sorted(line) if s in letters]==letters
                   for h,line in by_height.items() if h>key):
            continue
        values=[s for x,s in labels if x>x0]
        if len(values)!=1+3*n:
            continue
        points={}
        for i in range(n):
            group=values[1+3*i:4+3*i]
            if all(v=="/" for v in group):
                continue
            try:
                coords=list(map(float,group))
            except ValueError:
                continue
            if all(map(math.isfinite,coords)):
                points[letters[i]]=coords
        if points:
            rows.append(dict(member=side,station_label=label,station_m=int(chain[1])*1000+float(chain[2]),
                             points=points,source=provenance,units="m"))
    return sorted(rows,key=lambda r:r["station_m"])


def collect_drawings(project_root):
    root=Path(project_root)
    result={"drawing_sections":[],"setting_out":[],"drawing_geometry_notes":[]}
    candidates=defaultdict(list)
    for p in root.rglob("*.dxf"):
        if "Result" not in p.parts or not re.match(r"^S[0-9-]+[左右]幅箱梁",p.name):
            continue
        if p.stem.endswith(("箱梁一般构造图","箱梁放样示意图")):
            candidates[p.name].append(p)
    if not candidates:
        return result
    try:
        import ezdxf
        import shapely
    except ImportError:
        result["drawing_geometry_notes"].append("DXF 轮廓与放样表提取需要 ezdxf 和 shapely。")
        return result
    for name,paths in sorted(candidates.items()):
        paths.sort(key=lambda p:(len(p.parts),str(p)))
        path=paths[0]
        digests={hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        if len(digests)>1:
            result["drawing_geometry_notes"].append(name+" 有多个内容不同的同名版本，需指定签认版。")
            continue
        src=dict(path=path.relative_to(root).as_posix(),sha256=next(iter(digests)))
        side="左幅" if "左幅" in name else "右幅"
        try:
            m=ezdxf.readfile(path).modelspace()
            if "构造图" in name:
                if not any("毫米" in e.dxf.text and "尺寸" in e.dxf.text for e in m.query("TEXT")):
                    raise ValueError("一般构造图未找到尺寸单位毫米说明")
                result["drawing_sections"].extend(_section_rings(m,src,side))
            else:
                result["setting_out"].extend(_survey(m,src,side))
        except (ezdxf.DXFError, OSError, ValueError) as exc:
            result["drawing_geometry_notes"].append(name+"："+str(exc))
    return result
