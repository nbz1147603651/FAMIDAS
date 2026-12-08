import sys, tempfile, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from famidas.source import import_project
from famidas.model import build_model
from famidas.euro_convert import convert
from famidas.euro import design
from famidas.midas import build_plan
from famidas.midas_io import MidasClient, _resolve

F = (r"D:/WorkDocuments/ZJIC/B.PROJECTS/17.柬埔寨湄公河大桥/20260828校审记录单与图纸改动/"
     r"20260901金银岛中桥/20260901/构件计算/左幅/2 静力计算/等高通用箱梁1.json")
p = import_project("x.json", Path(F).read_bytes())
en, _ = convert(p, build_model(p))
em = build_model(en)
plan = build_plan(en, em, design(en, em, standard="EUROCODE"))
c = MidasClient()
out = Path(tempfile.mkdtemp(prefix="mvhl_"))
mvhl_spec = None
for spec in plan["requests"]:
    if spec["path"] == "/db/mvhl":
        mvhl_spec = spec
        break
    c.request(spec["method"], spec["path"], _resolve(spec["body"], out, spec))
print("model setup done; MVHL base:", json.dumps(mvhl_spec["body"]["Assign"]["1"], ensure_ascii=False)[:200])

base = mvhl_spec["body"]["Assign"]["1"]
for sc in [None, "EN 1991-2:2003", "EUROCODE", "EN1991-2:2003", "EN 1991-2", "EN1991-2"]:
    rec = {k: v for k, v in base.items() if k != "STANDARD_CODE"}
    if sc is not None:
        rec["STANDARD_CODE"] = sc
    try:
        c.request("POST", "/db/mvhl", {"Assign": {"1": rec}})
        print("ACCEPTED STANDARD_CODE =", repr(sc))
        break
    except Exception as e:
        print("reject", repr(sc), "->", str(e)[:120])