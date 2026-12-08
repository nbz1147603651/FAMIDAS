import io

P = r"D:\VScode_mac\FAMIDAS\_tools\build_knowledge.py"
s = io.open(P, encoding="utf-8").read()
i = s.find('if cid == "civilnx":')
seg = s[i:i + 1000]
io.open(r"D:\VScode_mac\FAMIDAS\_tools\_seg.txt", "w", encoding="utf-8").write(repr(seg))
print("len", len(seg))
