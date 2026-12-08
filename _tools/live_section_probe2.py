"""Second probe: which part of the original section POST made Civil reject it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
from famidas.midas_io import MidasClient, MidasError
from famidas.midas_geometry import native_strip_sections
from live_section_probe import loops, full_stiff


def record(section, name, stiff_keys=("AREA", "RYY", "RZZ", "CYP", "CYM", "CZP", "CZM")):
    g = {k: section[k] for k in ("area_m2", "cy_m", "cz_m", "iy_m4", "iz_m4")}
    stiff = full_stiff(g, section["rings"])
    outer = [p for r in section["rings"] if not r["hole"] for p in r["points"]]
    design = {"YBAR": g["cy_m"] - min(p[0] for p in outer), "ZBAR": g["cz_m"] - min(p[1] for p in outer)}
    return {"SECTTYPE": "VALUE", "CALC_OPT": True, "SECT_NAME": name,
            "SECT_BEFORE": {"SHAPE": "GEN", "OFFSET_PT": "CC", "OFFSET_CENTER": 0,
                            "USE_SHEAR_DEFORM": True,
                            "SECT_I": {**loops(section["rings"]),
                                       "STIFF": {k: stiff[k] for k in stiff_keys}, "DESIGN": design}}}


def main():
    package = json.loads(Path(r"D:\VScode_mac\FAMIDAS\examples\金银岛中桥-目录采集.json").read_text(encoding="utf-8"))
    sections = [s for s in package["sections"] if s.get("type") == "polygon"]
    client = MidasClient()
    client.request("POST", "/doc/new", {})
    client.request("PUT", "/db/unit", {"Assign": {"1": {"FORCE": "KN", "DIST": "M", "TEMPER": "C"}}})
    key = 0

    def post(label, assign):
        try:
            client.request("POST", "/db/sect", {"Assign": assign})
            print(f"[{label}] 接受")
            return True
        except MidasError as exc:
            print(f"[{label}] 失败: {exc}")
            return False

    cc = next(s for s in sections if "C-C" in s["name"] and "右幅" in s["name"])
    bb = next(s for s in sections if "B-B" in s["name"] and "右幅" in s["name"])
    key += 1; post("H 原命名 S1 右幅 · B-B", {str(key): record(cc, "S1 右幅 · B-B")})
    key += 1; post("I 命名含空格无中点", {str(key): record(cc, "S1 右幅 B-B")})
    key += 1; post("J 纯中文命名", {str(key): record(cc, "右幅C-C")})
    key += 1; post("K 英文命名", {str(key): record(cc, "S1-RC-CC")})
    key += 1; post("L B-B 截面(英文名)", {str(key): record(bb, "S2-RB-BB")})
    key += 1; post("M 四截面一次提交(英文名)", {str(key + i): record(s, f"S{i+1}") for i, s in enumerate(sections)})
    key += 4
    # Strip rectangles exactly as the program builds them for the Gauss integration.
    db = {}
    for s in sections:
        g = {**{k: s[k] for k in ("area_m2", "cy_m", "cz_m", "iy_m4", "iz_m4")}, "rings": s["rings"]}
        native_strip_sections(g, db, {})
    key += 1
    post(f"N 条带矩形 {len(db)} 个一次提交", {str(key + i): r for i, r in enumerate(db.values())})
    print("条带矩形示例:", json.dumps(next(iter(db.values())), ensure_ascii=False)[:300])
    print("完成")


if __name__ == "__main__":
    main()
