import sys, tempfile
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
STOP = sys.argv[1] if len(sys.argv) > 1 else "/db/tdna"

p = import_project("x.json", Path(F).read_bytes())
m = build_model(p)
opts = {"traffic": False} if (len(sys.argv) > 2 and sys.argv[2] == "notraffic") else {}
en, _ = convert(p, m, options=opts)
em = build_model(en)
r = design(en, em, standard="EUROCODE")
plan = build_plan(en, em, r)
c = MidasClient()
out = Path(tempfile.mkdtemp(prefix="tdna_probe_"))
for spec in plan["requests"]:
    body = _resolve(spec["body"], out, spec)
    try:
        c.request(spec["method"], spec["path"], body)
        print("OK  ", spec["method"], spec["path"], spec["label"])
    except Exception as e:
        print("FAIL", spec["path"], spec["label"], "->", str(e)[:300])
        break
    if spec["path"] == STOP:
        print("reached", STOP)
        break