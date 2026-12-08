# -*- coding: utf-8 -*-
import io, re, struct, sys, zipfile
import olefile
NAME_RE=re.compile(rb"^[A-Za-z_][A-Za-z0-9_]{2,63}$")
def load_p1(src):
    z=zipfile.ZipFile(src); inner=[n for n in z.namelist() if n.lower().endswith(".bdn")][0]
    ole=olefile.OleFileIO(io.BytesIO(z.read(inner)))
    return ole.openstream(["P1Manager"]).read()
def read_str(buf,off):
    if off>=len(buf): return None,off
    b=buf[off]
    if b==0xFF:
        if off+3>len(buf): return None,off
        (n,)=struct.unpack_from("<H",buf,off+1); s=off+3
    else:
        n=b; s=off+1
    if n==0: return b"",s
    if s+n>len(buf): return None,off
    return buf[s:s+n],s+n
def printable(seg):
    i=0
    while i<len(seg):
        b=seg[i]
        if b<0x80:
            if b<0x20 or b==0x7F: return False
            i+=1; continue
        if i+1>=len(seg) or not (0xA1<=seg[i+1]<=0xFE): return False
        i+=2
    return True
def strs(buf,start,end,limit=400):
    out=[];p=start
    while p<end and len(out)<limit:
        seg,nxt=read_str(buf,p)
        if seg is None or not seg or len(seg)>300: p+=1; continue
        if printable(seg):
            try: t=seg.decode("gbk")
            except UnicodeDecodeError: p+=1; continue
            out.append((p,t)); p=nxt
        else: p+=1
    return out
raw=load_p1(sys.argv[1])
tags=[]
i=0
while True:
    i=raw.find(b"\xff\xff",i)
    if i<0 or i+6>len(raw): break
    schema,ln=struct.unpack_from("<HH",raw,i+2)
    if 0<ln<=64 and i+6+ln<=len(raw):
        nm=raw[i+6:i+6+ln]
        if NAME_RE.match(nm): tags.append((i,nm.decode("ascii"),i+6+ln))
    i+=2
print("类标记 %d 个:"%len(tags))
for k,(o,n,e) in enumerate(tags):
    print("  #%-2d @0x%08x %s"%(k,o,n))
for k,(o,n,e) in enumerate(tags):
    if "BridgeTable" in n or "Qiao" in n or "Scheme" in n:
        end=tags[k+1][0] if k+1<len(tags) else len(raw)
        ss=strs(raw,e,min(end,e+3000))
        print("=== %s 区域 [0x%08x,0x%08x) %d 串 ==="%(n,e,end,len(ss)))
        print("   "+" | ".join(t for _o,t in ss[:60]))
