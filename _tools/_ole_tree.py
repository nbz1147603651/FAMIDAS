# -*- coding: utf-8 -*-
import io, sys, zipfile, collections
import olefile
src=sys.argv[1]
z=zipfile.ZipFile(src)
inner=[n for n in z.namelist() if n.lower().endswith(".bdn")][0]
ole=olefile.OleFileIO(io.BytesIO(z.read(inner)))
ents=ole.listdir(streams=True, storages=True)
print("条目总数 %d"%len(ents))
tops=collections.Counter(e[0] for e in ents)
print("=== 顶层条目 ===")
for k,v in sorted(tops.items(), key=lambda kv:(-kv[1],kv[0])):
    print("  %-46s 子项 %d"%(k,v))
print("=== 全部条目（按路径） ===")
for e in sorted(ents, key=lambda x:(len(x),x)):
    path="/".join(e)
    try: sz=ole.get_size(e)
    except Exception: sz="(storage)"
    print("  %-58s %s"%(path,sz))
