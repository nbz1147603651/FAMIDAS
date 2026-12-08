import json, io, sys
p = r"D:\VScode_mac\FAMIDAS\_poc_work\_idx_foca\bdn_index.json"
d = json.load(open(p, encoding="utf-8"))
print("TOP KEYS:", list(d.keys()))
for k, v in d.items():
    if isinstance(v, list):
        print(f"  {k}: list[{len(v)}]")
        if v and isinstance(v[0], dict):
            print(f"    [0] keys: {list(v[0].keys())}")
    elif isinstance(v, dict):
        print(f"  {k}: dict({len(v)}) keys={list(v.keys())[:12]}")
    else:
        print(f"  {k} = {v!r}")
