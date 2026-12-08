"""Read-only capture of 方案设计师 drawing outputs, with source-level provenance."""

from collections import Counter
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile

from .geometry import number
from .drawing_geometry import collect_drawings
from .survey import survey_tracks


def _point(element):
    return [number(element.findtext(k),k) for k in ("x","y")]


def _entries(group):
    if group is None:
        return []
    items = group.findall("item")
    if int(group.findtext("count","-1")) != len(items):
        raise ValueError("Boost 序列条数与 count 字段不符")
    return items


def _xml(path, member, source, p):
    if path.stat().st_size > 32*1024*1024:
        raise ValueError("钢束断面 XML 大于 32 MiB")
    root = ET.parse(path).getroot()
    if root.tag!="boost_serialization" or root.find("dms_") is None or root.find("steelData_") is None:
        raise ValueError("钢束断面导出结构不受支持")
    records, ordinal = {}, len(p["tendons"])
    for item in _entries(root.find("steelData_")):
        ident = int(item.findtext("first"))
        props = item.find("second/px")
        if props is None or props.get("object_id_reference"):
            raise ValueError("钢束属性引用形式未识别")
        if ident in records:
            raise ValueError(f"钢束属性编号 {ident} 重复")
        fields = {n.tag:n.text or "" for n in props}
        records[ident] = {"id":ordinal+len(records)+1,"name":"","source_id":ident, "member":member,
            "strands":int(fields["m_GS"]),"jacking_stress_mpa":number(fields["m_ZLKZYL"],"张拉控制应力"),
            "grade":fields["m_MatType"], "start_anchor":fields["m_StartMJ"], "end_anchor":fields["m_EndMJ"],
            "duct":fields["m_BWG"], "source":source,"source_fields":fields, "observations":[]}
    for item in _entries(root.find("dms_")):
        section = item.findtext("first")
        ref = _point(item.find("second/px/ptLeftTop"))
        points = []
        for field,zone in (("dmPts_fb","腹板"),("dmPts_tb","顶板"),("dmPts_bb","底板")):
            for pt in _entries(item.find(f"second/px/{field}")):
                ident = int(pt.findtext("m_OneBeamId"))
                if ident not in records:
                    raise ValueError(f"断面 {section} 钢束 {ident} 缺少属性")
                xy = _point(pt.find("m_Pt"))
                label = pt.findtext("m_SteelbeamName","")
                note = pt.findtext("m_note","")
                point = {"name":label,"source_id":ident,"zone":note or zone,"region":zone,"xy_source":xy,
                         "offset_from_top_left_source":[xy[0]-ref[0],xy[1]-ref[1]],"source_type":pt.findtext("m_Type")}
                points.append(point)
                row = records[ident]
                if row["name"] and row["name"]!=label:
                    raise ValueError(f"钢束 {ident} 名称在断面间不一致")
                row["name"] = label
                row["observations"].append({"section":section,**point})
        p["section_observations"].append({"name":section, "member":member,"ref_point_source":ref,"tendon_points":points,
            "source":source,"axes":"断面二维绘图 X/Y；相对坐标取钢束点减 ptLeftTop","unit":"mm"})
    p["tendons"].extend(records.values())


_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _material_sheet(path, source, p):
    # Use OOXML cells directly: writer-generated sheet dimensions can say A1:A1.
    with zipfile.ZipFile(path) as z:
        def xml(name):
            if z.getinfo(name).file_size > 24*1024*1024:
                raise ValueError("材料表超出读取上限")
            return ET.fromstring(z.read(name))
        ss = ["".join(x.itertext()) for x in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        sheet = xml("xl/worksheets/sheet1.xml")
    headers = {}
    for row in sheet.iter(_NS+"row"):
        cells = {}
        for c in row.iter(_NS+"c"):
            key = c.attrib["r"]
            col = re.sub(r"[0-9]+$", "", key)
            text = c.findtext(_NS+"v")
            if c.get("t")=="s" and text is not None:
                text = ss[int(text)]
            elif c.get("t")=="inlineStr":
                text = "".join(c.find(_NS+"is").itertext())
            if text is not None:
                cells[col] = (key,text)
        if not headers:
            headers = {col:v for col,(_,v) in cells.items()}
            if headers.get("A")!="材料及部位" or headers.get("B")!="部位备注":
                return
            continue
        for col,(coord,text) in cells.items():
            if col in ("A","B","C") or col not in headers:
                continue
            item = {"member":path.stem,"part":cells.get("A",("",""))[1],"note":cells.get("B",("",""))[1],
                    "source":source,"sheet":"sheet1","cell":coord,"item":headers[col],"value":text}
            p["material_quantities"].append(item)
            # The per-component steel-mass schedule is evidence of quantities, not a bar layout.
            if headers[col].startswith("普通钢筋:"):
                p["reinforcement"].append({**item,"id":len(p["reinforcement"])+1,
                    "name":item["note"]+" · "+headers[col].split("%%")[-1],"type":"quantity_only"})


def _outline(p, obj, source):
    if obj["name"] != "Dm" or obj["object_type"] not in ("QXBJH","ZXBJH"):
        return
    segments = [l for l in obj["lines"] if l["group"].startswith("Dm=HlOut&")
                and not l["group"].startswith(("Dm=HlOut&Ck","Dm=HlOut&Bot$M"))]
    if not segments or any(l["type"]!=1 or l["has_curve"] for l in segments):
        return
    xy = []
    for line in segments:
        x1,y1,x2,y2,_ = line["coordinates"]
        if xy and math.dist(xy[-1], (x1,y1))>1e-3:
            return
        if not xy:
            xy.append([x1,y1])
        xy.append([x2,y2])
    if math.dist(xy[0],xy[-1])>1e-3 or len(xy)<4:
        return
    xy.pop()
    points = [[x/1000,y/1000] for x,y in xy]
    depth_line = next((l for l in obj["lines"] if l["group"].startswith("Dm=HlOut&Bot$M")
                       and l["type"]==1),None)
    key = "起端" if obj["object_type"]=="QXBJH" else "终端"
    datum = {"id":len(p["sections"])+1,"name":obj["member"]+" · "+key+"横梁外边界","member":obj["member"],
             "type":"drawing_outline","rings":[{"hole":False, "points":points}], "source":source,
             "source_object":obj["rowid"],"source_lines":[l["rowid"] for l in segments],
             "width_m":max(x for x,y in points)-min(x for x,y in points),"complete_net_section":False}
    if depth_line:
        _,y1,_,y2,_ = depth_line["coordinates"]
        datum.update(height_m=abs(y2-y1)/1000,depth_source_line=depth_line["rowid"])
    p["sections"].append(datum)


def _qbim(path, source, p):
    uri = path.resolve().as_uri()+"?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        objects = {}
        for rid,ctype,member,kind,name in db.execute("SELECT rowid,comptype,compname,objtype,objname FROM qbim_object ORDER BY rowid"):
            objects[rid] = {"source":source,"rowid":rid,"component_type":ctype,"member":member,"object_type":kind,"name":name,"lines":[]}
        for row in db.execute("""SELECT a.ownerid, a.name, l.rowid, l.type, l.name, x1,x2,x3,x4,x5, l.curve IS NOT NULL
                                 FROM qbim_line l JOIN qbim_anyline a ON a.rowid=l.ownerid ORDER BY l.rowid"""):
            owner,group,rid,kind,name,*coords,curve = row
            if owner in objects:
                objects[owner]["lines"].append({"rowid":rid,"group":group,"type":kind,"name":name,
                                                "coordinates":coords,"has_curve":bool(curve)})
        for obj in objects.values():
            _outline(p,obj,source)
        p["qbim_objects"].extend(objects.values())


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def capture_directory(path):
    base = Path(path).expanduser().resolve(strict=True)
    if base.is_file() and base.suffix.lower()==".bdn":
        base=base.parent
    if not base.is_dir():
        raise ValueError("请选择方案设计师项目目录")
    p={"schema":"designer-directory/1","name":base.name,"units":{"length":"m","force":"kN"}}
    for k in ("evidence_files","drawing_files","section_observations","material_quantities","qbim_objects",
              "nodes","elements","spans","sections","materials","supports","reinforcement","tendons",
              "load_cases","connections","issues","project_evidence"):
        p[k]=[]
    paths = sorted(f for f in base.rglob("*") if f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(base))
    roles = Counter()
    for f in paths:
        src = f.relative_to(base).as_posix()
        lower = f.name.lower()
        role = ""
        handler = None
        if lower=="zlgsdmforothers.xml":
            role="钢束断面及属性"
            handler=lambda: _xml(f,f.parent.name,src,p)
        elif lower=="th.draw.qbim":
            role="QBIM 绘图对象"
            handler=lambda: _qbim(f,src,p)
        elif f.suffix.lower()==".xlsx" and f.parent.name=="材料" and not f.name.startswith("~$"):
            role="材料分部位数量"
            handler=lambda: _material_sheet(f,src,p)
        elif f.suffix.lower()==".bdn":
            role="方案设计师源工程"
        elif f.suffix.lower()==".json" and any("静力计算" in part for part in f.parts):
            role="静力计算导出候选"
        if role:
            if handler:
                try:
                    handler()
                except (ValueError,AttributeError,IndexError,KeyError,ET.ParseError,sqlite3.DatabaseError,
                        zipfile.BadZipFile) as exc:
                    raise ValueError(f"{src} 无法完整读取：{exc}") from None
            p["evidence_files"].append({"path":src,"role":role,"bytes":f.stat().st_size,"sha256":_digest(f)})
            roles[role]+=1
        if f.suffix.lower() in (".pdf",".dxf",".dwg"):
            p["drawing_files"].append({"path":src,"bytes":f.stat().st_size,"format":f.suffix[1:].upper()})
    if not roles:
        raise ValueError("所选目录未找到 BDN、钢束 XML、QBIM 或工程材料表")
    drawings = collect_drawings(base)
    for section in drawings["drawing_sections"]:
        section["id"] = len(p["sections"])+1
        p["sections"].append(section)
    p.update(drawings)
    p["survey_tracks"] = survey_tracks(p["setting_out"])
    # Attach a signed-off observation only to the exact file revisions reviewed.
    catalog_dir = Path(__file__).resolve().parents[2]/"examples"
    for catalog in sorted(catalog_dir.glob("*图纸核对.json")):
        review = json.loads(catalog.read_text(encoding="utf-8"))
        refs = review.get("reviewed_files",[])
        if refs and all((base/r["file"]).is_file() and _digest(base/r["file"]) == r["sha256"] for r in refs):
            p["project_evidence"].extend(review["project_evidence"])
            p.setdefault("reviewed_files",[]).extend(refs)
    p["issues"].append("出图资料需补充轴线、边界、净截面、支座方向与刚度、施工阶段和规范工况后才能求解")
    if p["tendons"]:
        p["issues"].append("断面钢束点缺少顺桥向里程及平竖弯过渡定义，须核对三维钢束、张拉和损失")
    p["description"]="项目目录只读采集。钢束点为绘图断面坐标，材料数量保留来源单元格。"
    return p
