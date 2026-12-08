"""Traceable survey geometry. Each continuous point family remains independent."""

import csv
from io import StringIO
from itertools import groupby


REVIEWED_SURVEY_SHEETS = {
    "c03f6d3b56a207852f6b4288383ae2f9db33f1a38c62acc895093e0b0354354a": "S4-6-6-1 第1页",
    "102863e8a1307562bcaca5b22eb378144d2a63647d1ba51a5ca63660243e23e4": "S4-6-6-12 第1页",
}
_DEFINITIONS = {"A":"图示左侧翼缘边的桥面标高点", "B":"图示左侧外腹板与箱底交点",
                "C":"图示右侧外腹板与箱底交点", "D":"图示右侧翼缘边的桥面标高点",
                "E":"设计高程标注点，桥面标高"}


def survey_tracks(observations):
    """Split a track at absent table entries. Never infer a missing XYZ point."""
    tracks = []
    def group(row):
        return row["member"],row["source"]["path"],row["source"]["sha256"]
    rows = sorted(observations,key=lambda r:(group(r),r["station_m"]))
    for (member,path,digest),items in groupby(rows,key=group):
        stations = list(items)
        families = sorted({letter for r in stations for letter in r["points"]})
        for letter in families:
            line = None
            for r in stations:
                if letter not in r["points"]:
                    line = None
                    continue
                if line is None:
                    reviewed = REVIEWED_SURVEY_SHEETS.get(digest)
                    line = {"id":len(tracks)+1, "member":member, "point":letter,
                            "meaning":_DEFINITIONS.get(letter,"待核点位") if reviewed else "原图表内点号，部位待核",
                            "units":"m","reference":reviewed or "原图控制点坐标高程表",
                            "source":{"path":path,"sha256":digest},"vertices":[]}
                    tracks.append(line)
                line["vertices"].append({"station_label":r["station_label"],"station_m":r["station_m"],
                                         "xyz":r["points"][letter]})
    return tracks


def survey_csv(tracks):
    stream = StringIO(newline="")
    w = csv.writer(stream)
    w.writerow(["轨迹","桥幅","点号","部位","桩号","里程_m","原图X_m","原图Y_m","原图高程H_m","源文件","SHA256"])
    for track in tracks:
        for v in track["vertices"]:
            w.writerow([track["id"],track["member"],track["point"],track["meaning"],v["station_label"],
                        v["station_m"],*v["xyz"],track["source"]["path"],track["source"]["sha256"]])
    return stream.getvalue().encode("utf-8-sig")


def survey_dxf(tracks):
    if not tracks:
        raise ValueError("本项目没有放样轨迹")
    records = ["999","FAMIDAS survey outlines in metres; X,Y,H retained from source tables. Not analysis axes.",
               "0","SECTION","2","HEADER","9","$ACADVER","1","AC1009","0","ENDSEC",
               "0","SECTION","2","ENTITIES"]
    for t in tracks:
        # Numeric identifiers make ASCII R12 layer names unambiguous across encodings.
        side = {"左幅":"L","右幅":"R"}.get(t["member"],"M")
        family = t["point"] if t["point"] in ("A","B","C","D","E") else "P"
        layer = f"SURVEY_{side}_{family}_{t['id']}"
        single = len(t["vertices"])==1
        if not single:
            records.extend(["0","POLYLINE","8",layer,"66","1","70","8","10","0","20","0","30","0"])
        for v in t["vertices"]:
            records.extend(["0","POINT" if single else "VERTEX","8",layer])
            for k,value in zip(("10","20","30"),v["xyz"]):
                records.extend((k,format(value,".15g")))
            if not single:
                records.extend(("70","32"))
        if not single:
            records.extend(("0","SEQEND","8",layer))
    records.extend(("0","ENDSEC","0","EOF"))
    return ("\r\n".join(records)+"\r\n").encode("ascii")
