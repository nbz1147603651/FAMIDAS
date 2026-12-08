"""Planar DXF outlines for cross-section review and MIDAS Sectional Property Calculator."""

from .bridge_doctor import _section_geometry
from .geometry import number


def section_at(section, station_m=None):
    if station_m is None:
        if section.get("rings"):
            return section
        raise ValueError("所选截面没有可解析的轮廓")
    x = number(station_m,"截面导出里程")
    if "source_definition" not in section:
        if section.get("rings"):
            return section
        raise ValueError("参数化截面没有轮廓")
    if not section["start_m"] <= x <= section["end_m"]:
        raise ValueError("截面导出里程超出构件长度")
    return _section_geometry(section["source_definition"],x,section["station_labels"])


def section_dxf(section, station_m=None):
    """ASCII DXF R12 in millimetres, with closed outer and void contours in separate layers."""
    rings = section_at(section, station_m)["rings"]
    content = []
    def pair(code, value):
        content.extend((str(code), str(value)))

    pair(999,"FAMIDAS section coordinates in millimetres. DXF X = local y, DXF Y = local z.")
    pair(0,"SECTION")
    pair(2,"HEADER")
    pair(9,"$ACADVER")
    pair(1,"AC1009")
    pair(0,"ENDSEC")
    pair(0,"SECTION")
    pair(2,"TABLES")
    pair(0,"TABLE")
    pair(2,"LAYER")
    pair(70,2)
    for layer,color in (("OUTER",7),("VOID",4)):
        pair(0,"LAYER")
        pair(2,layer)
        pair(70,0)
        pair(62,color)
        pair(6,"CONTINUOUS")
    pair(0,"ENDTAB")
    pair(0,"ENDSEC")
    pair(0,"SECTION")
    pair(2,"ENTITIES")
    for ring in rings:
        layer = "VOID" if ring["hole"] else "OUTER"
        if len(set(map(tuple,ring["points"])))<3 and ring["hole"]:
            continue
        pair(0,"POLYLINE")
        pair(8,layer)
        pair(66,1)
        pair(70,1)
        pair(10,0)
        pair(20,0)
        pair(30,0)
        for y,z in ring["points"]:
            pair(0,"VERTEX")
            pair(8,layer)
            pair(10,format(y*1000,".12g"))
            pair(20,format(z*1000,".12g"))
            pair(30,0)
        pair(0,"SEQEND")
        pair(8,layer)
    pair(0,"ENDSEC")
    pair(0,"EOF")
    return ("\r\n".join(content)+"\r\n").encode("ascii")
