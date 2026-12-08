import sys
import traceback

sys.path.insert(0, r'D:\VScode_mac\FAMIDAS')

from famidas.workspace import Workspace

ws = Workspace(r'D:\VScode_mac\FAMIDAS\.famidas')
catalog = ws.catalog()
print("defaultId:", catalog["defaultId"])
print("projects:", len(catalog["projects"]))
for p in catalog["projects"]:
    key = p["id"]
    try:
        row = ws.record(key)
        status = "ok  filename=%s" % row["filename"]
    except Exception as exc:
        status = "FAIL %s: %s" % (type(exc).__name__, exc)
    print("  %s  %-40s %s" % (key[:12], p["name"][:40], status))
