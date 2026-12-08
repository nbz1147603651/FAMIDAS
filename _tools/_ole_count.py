import io, sys, zipfile
import olefile
z=zipfile.ZipFile(sys.argv[1]); inner=[n for n in z.namelist() if n.lower().endswith(".bdn")][0]
ole=olefile.OleFileIO(io.BytesIO(z.read(inner)))
st=ole.listdir(streams=True, storages=False)
sg=ole.listdir(streams=False, storages=True)
print("流 %d，存储 %d，合计 %d" % (len(st), len(sg), len(st)+len(sg)))
print("存储:", ["/".join(e) for e in sg])
