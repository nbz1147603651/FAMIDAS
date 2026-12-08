"""Third probe: replay the original failing section POST and isolate the difference."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
from famidas.midas_io import MidasClient, MidasError
from famidas.midas_geometry import native_strip_sections
from live_section_probe import loops


def gen_record(section, name, relative):
    g = {k: section[k] for k in ("area_m2", "cy_m", "cz_m", "iy_m4", "iz_m4")}
    cy, cz = (g["cy_m"], g["cz_m"]) if relative else (0.0, 0.0)
    poly = {}
    for ring in section["rings"]:
        pts = [list(p) for p in ring["points"]]
        if pts[0] == pts[-1]:
            pts.pop()
        area2 = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(pts, pts[1:] + pts[:1]))
        if (area2 < 0) != ring["hole"]:
            pts.reverse()
        key = "INNER_POLYGON" if ring["hole"] else "OUTER_POLYGON"
        poly.setdefault(key, []).append({"VERTEX": [{"X": y - cy, "Y": z - cz} for y, z in pts]})
    outer = [p for r in section["rings"] if not r["hole"] for p in r["points"]]
    ys, zs = zip(*outer)
    return {"SECTTYPE": "VALUE", "CALC_OPT": True, "SECT_NAME": name,
            "SECT_BEFORE": {"SHAPE": "GEN", "OFFSET_PT": "CC", "OFFSET_CENTER": 0,
                            "USE_SHEAR_DEFORM": True,
                            "SECT_I": {**poly,
                                       "STIFF": {"AREA": g["area_m2"], "RYY": g["iy_m4"], "RZZ": g["iz_m4"],
                                                 "CYP": max(ys) - g["cy_m"], "CYM": g["cy_m"] - min(ys),
                                                 "CZP": max(zs) - g["cz_m"], "CZM": g["cz_m"] - min(zs)},
                                       "DESIGN": {"YBAR": g["cy_m"] - min(ys), "ZBAR": g["cz_m"] - min(zs)}}}}


def main():
    original = json.loads(Path(r"D:\VScode_mac\FAMIDAS\output\jinyindao-section-validation"
                               r"\a556d4019228465f9bcc5dfdf47684d3\plan.json").read_text(encoding="utf-8"))
    assign = next(r["body"]["Assign"] for r in original["requests"] if r["path"] == "/db/sect")
    kinds = {}
    for k, v in assign.items():
        kinds.setdefault(v.get("SECTTYPE"), []).append(k)
    print("原始提交:", {k: len(v) for k, v in kinds.items()}, "键范围", min(map(int, assign)), "-", max(map(int, assign)))
    first = assign["1"]
    print("原始第 1 条:", json.dumps(first, ensure_ascii=False)[:420])

    package = json.loads(Path(r"D:\VScode_mac\FAMIDAS\examples\金银岛中桥-目录采集.json").read_text(encoding="utf-8"))
    sections = [s for s in package["sections"] if s.get("type") == "polygon"]
    client = MidasClient()
    client.request("POST", "/doc/new", {})
    client.request("PUT", "/db/unit", {"Assign": {"1": {"FORCE": "KN", "DIST": "M", "TEMPER": "C"}}})

    def post(label, payload):
        try:
            client.request("POST", "/db/sect", {"Assign": payload})
            print(f"[{label}] 接受")
        except MidasError as exc:
            print(f"[{label}] 失败: {exc}")

    post("1 原样重放原始提交", assign)
    post("2 形心相对坐标 4 截面", {str(i + 1): gen_record(s, f"R{i+1}", True) for i, s in enumerate(sections)})
    post("3 绝对坐标 4 截面", {str(i + 11): gen_record(s, f"A{i+1}", False) for i, s in enumerate(sections)})
    db = {}
    for s in sections:
        g = {**{k: s[k] for k in ("area_m2", "cy_m", "cz_m", "iy_m4", "iz_m4")}, "rings": s["rings"]}
        native_strip_sections(g, db, {})
    mixed = {str(i + 21): gen_record(s, f"M{i+1}", True) for i, s in enumerate(sections)}
    for i, r in enumerate(db.values()):
        mixed[str(i + 31)] = r
    post(f"4 混合提交 GEN×{len(sections)} + 条带×{len(db)}", mixed)
    print("完成")


if __name__ == "__main__":
    main()
