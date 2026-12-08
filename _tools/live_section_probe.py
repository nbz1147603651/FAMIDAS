"""Probe which GEN polygon section record Civil NX accepts. Writes only to a blank document."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from famidas.midas_io import MidasClient, MidasError, _project_counts, _nonempty


def rings_of(section):
    return section["rings"]


def loops(rings):
    out = {"OUTER_POLYGON": [], "INNER_POLYGON": []}
    for ring in rings:
        pts = [list(p) for p in ring["points"]]
        if pts[0] == pts[-1]:
            pts.pop()
        area2 = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(pts, pts[1:] + pts[:1]))
        if (area2 < 0) != ring["hole"]:
            pts.reverse()
        out["INNER_POLYGON" if ring["hole"] else "OUTER_POLYGON"].append(
            {"VERTEX": [{"X": round(y, 9), "Y": round(z, 9)} for y, z in pts]})
    return {k: v for k, v in out.items() if v}


def perimeter(pts):
    return sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(pts, pts[1:] + pts[:1]))


def full_stiff(g, rings):
    outer = [p for r in rings if not r["hole"] for p in r["points"]]
    ys, zs = zip(*outer)
    cy, cz = g["cy_m"], g["cz_m"]
    top = [p for p in outer if abs(p[1] - max(zs)) < 1e-6]
    bot = [p for p in outer if abs(p[1] - min(zs)) < 1e-6]
    ty0, ty1 = min(p[0] for p in top), max(p[0] for p in top)
    by0, by1 = min(p[0] for p in bot), max(p[0] for p in bot)
    return {
        "AREA": g["area_m2"], "ASY": 0.5 * g["area_m2"], "ASZ": 0.5 * g["area_m2"],
        "RXX": 0.1 * g["iy_m4"], "RYY": g["iy_m4"], "RZZ": g["iz_m4"],
        "CYP": max(ys) - cy, "CYM": cy - min(ys), "CZP": max(zs) - cz, "CZM": cz - min(zs),
        "QYB": 0.0, "QZB": 0.0,
        "X": [ty0 - cy, ty1 - cy, by1 - cy, by0 - cy],
        "Y": [max(zs) - cz, max(zs) - cz, min(zs) - cz, min(zs) - cz],
    }


def candidates(g, rings, name):
    poly = loops(rings)
    outer = [p for r in rings if not r["hole"] for p in r["points"]]
    holes = [p for r in rings if r["hole"] for p in r["points"]]
    peri = {"PERIOUT": perimeter([list(r["points"]) for r in rings if not r["hole"]][0])}
    if holes:
        peri["PERIIN"] = sum(perimeter(list(r["points"])) for r in rings if r["hole"])
    stiff = full_stiff(g, rings)
    design = {"YBAR": g["cy_m"] - min(p[0] for p in outer), "ZBAR": g["cz_m"] - min(p[1] for p in outer)}
    sect_i_full = {**peri, "STIFF": stiff, "DESIGN": design, **poly}
    sect_i_poly = {**poly}
    sect_i_poly_stiff = {**poly, "STIFF": stiff, "DESIGN": design}
    offsets = {"OFFSET_PT": "CC", "OFFSET_CENTER": 0, "USER_OFFSET_REF": 0, "HORZ_OFFSET_OPT": 0,
               "USERDEF_OFFSET_YI": 0, "VERT_OFFSET_OPT": 0, "USERDEF_OFFSET_ZI": 0,
               "USE_SHEAR_DEFORM": True, "USE_WARPING_EFFECT": False}
    out = []
    out.append(("A 手册完整记录(无CALC_OPT)", {"SECT_NAME": name, "SECTTYPE": "VALUE",
               "SECT_BEFORE": {"SHAPE": "GEN", "SECT_I": sect_i_full}}))
    out.append(("B 手册完整记录+CALC_OPT", {"SECT_NAME": name, "SECTTYPE": "VALUE", "CALC_OPT": True,
               "SECT_BEFORE": {"SHAPE": "GEN", "SECT_I": sect_i_full}}))
    out.append(("C 仅多边形+CALC_OPT", {"SECT_NAME": name, "SECTTYPE": "VALUE", "CALC_OPT": True,
               "SECT_BEFORE": {"SHAPE": "GEN", "SECT_I": sect_i_poly}}))
    out.append(("D 多边形+STIFF+CALC_OPT", {"SECT_NAME": name, "SECTTYPE": "VALUE", "CALC_OPT": True,
               "SECT_BEFORE": {"SHAPE": "GEN", "SECT_I": sect_i_poly_stiff}}))
    out.append(("E 仅多边形(无CALC_OPT)", {"SECT_NAME": name, "SECTTYPE": "VALUE",
               "SECT_BEFORE": {"SHAPE": "GEN", "SECT_I": sect_i_poly}}))
    out.append(("F 完整记录+偏移字段", {"SECT_NAME": name, "SECTTYPE": "VALUE", "CALC_OPT": True,
               "SECT_BEFORE": {**offsets, "SHAPE": "GEN", "SECT_I": sect_i_full}}))
    out.append(("G 当前程序记录(复现)", {"SECTTYPE": "VALUE", "CALC_OPT": True, "SECT_NAME": name,
               "SECT_BEFORE": {"SHAPE": "GEN", "OFFSET_PT": "CC", "OFFSET_CENTER": 0,
                               "USE_SHEAR_DEFORM": True,
                               "SECT_I": {**poly, "STIFF": {k: stiff[k] for k in
                                           ("AREA", "RYY", "RZZ", "CYP", "CYM", "CZP", "CZM")},
                                          "DESIGN": design}}}))
    return out


def main():
    package = json.loads(Path(r"D:\VScode_mac\FAMIDAS\examples\金银岛中桥-目录采集.json").read_text(encoding="utf-8"))
    section = next(s for s in package["sections"] if s.get("type") == "polygon" and "C-C" in s["name"])
    g = {k: section[k] for k in ("area_m2", "cy_m", "cz_m", "iy_m4", "iz_m4")}
    client = MidasClient()
    status = client.request("GET", "/ope/projectstatus")
    counts = _project_counts(status)
    print("当前文档:", {k: v for k, v in counts.items() if v})
    client.request("POST", "/doc/new", {})
    client.request("PUT", "/db/unit", {"Assign": {"1": {"FORCE": "KN", "DIST": "M", "TEMPER": "C"}}})
    print(f"试验截面: {section['name']}  A={g['area_m2']:.6f} Iy={g['iy_m4']:.6f} Iz={g['iz_m4']:.6f} "
          f"外环点={len([p for r in section['rings'] if not r['hole'] for p in r['points']])} "
          f"空腔={sum(1 for r in section['rings'] if r['hole'])}")
    accepted = []
    for index, (label, record) in enumerate(candidates(g, section["rings"], "PROBE"), 1):
        record["SECT_NAME"] = f"PROBE{index}"
        try:
            client.request("POST", "/db/sect", {"Assign": {str(index): record}})
        except MidasError as exc:
            print(f"[{label}] 失败: {exc}")
            continue
        print(f"[{label}] 接受")
        accepted.append((index, label))
    if accepted:
        props = client.request("GET", "/ope/sectprop")
        for index, label in accepted:
            rows = {str(r[0]).lower(): r[1:] for r in props.get("SECTPROP", {}).get(str(index), {}).get("DATA", [])}
            wanted = ("area", "iyy", "izz", "asy", "asz", "ixx")
            print(f"  回读 [{label}]: " + "  ".join(
                f"{k}={rows[k][0]} {rows[k][1]}" for k in wanted if k in rows))
        for key in ("AREA", "IYY", "IZZ"):
            pass
    print("完成")


if __name__ == "__main__":
    main()
