import sys, io, zipfile
import olefile
p=sys.argv[1]
with open(p,"rb") as fh:
    head=fh.read(16)
print("magic:", head.hex(), head[:8])
print("is zip:", zipfile.is_zipfile(p))
print("is ole:", olefile.isOleFile(p))
if olefile.isOleFile(p):
    ole=olefile.OleFileIO(p)
    ents=["/".join(e) for e in ole.listdir(streams=True, storages=False)]
    print("OLE 流 %d 个:" % len(ents))
    for e in ents[:40]:
        print("   ", e)
