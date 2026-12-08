# -*- coding: utf-8 -*-
import io, re, sys, zipfile
import olefile
src=sys.argv[1]
z=zipfile.ZipFile(src)
inner=[n for n in z.namelist() if n.lower().endswith(".bdn")][0]
ole=olefile.OleFileIO(io.BytesIO(z.read(inner)))
GBK=re.compile(rb"(?:[\xb0-\xf7][\xa1-\xfe]){2,}")
ASC=re.compile(rb"[\x20-\x7e]{4,}")
for e in sorted(ole.listdir(streams=True, storages=False), key=lambda x:"/".join(x)):
    path="/".join(e)
    if not any(k in path for k in ("方案资料","设计资料","模板对象列表","P1Manager")):
        continue
    try:
        data=ole.openstream(e).read()
    except Exception as exc:
        print("## %s ERR %s"%(path,exc)); continue
    head=data[:32]
    print("## %-44s %8d  head=%s"%(path,len(data),head.hex()))
    if len(data)<=4000:
        ss=[m.group(0).decode("gbk","ignore") for m in GBK.finditer(data)]
        aa=[m.group(0).decode("ascii") for m in ASC.finditer(data)]
        print("   GBK:",ss[:60])
        print("   ASC:",aa[:30])
    else:
        ss=[m.group(0).decode("gbk","ignore") for m in GBK.finditer(data[:200000])]
        print("   GBK(前200KB):",ss[:80])
