import json
p = r"D:\VScode_mac\FAMIDAS\examples\金银岛中桥-上部图纸总册.json"
d = json.load(open(p, encoding="utf-8"))
print("top keys:", list(d.keys()))
for k in ("unresolved", "unresolved_items", "open_items", "questions"):
    if k in d:
        v = d[k]
        print(k, "count", len(v) if isinstance(v, (list, dict)) else v)
        if isinstance(v, list):
            for it in v[:20]:
                print("   ", json.dumps(it, ensure_ascii=False)[:160])
