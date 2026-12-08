import olefile, os, binascii
OUT=r"D:\VScode_mac\FAMIDAS\output\bdn"
p=os.path.join(OUT,"20260901.bdn")
with olefile.OleFileIO(p) as ole:
    for name in ["方案资料-桥梁表","方案资料-桥幅配置表","图纸_20774","属性汇总_20774","纵梁骨架_20774","设计资料-技术标准"]:
        raw=ole.openstream([name]).read()
        print("==",name,len(raw))
        print(binascii.hexlify(raw[:120]).decode())
    raw=ole.openstream(["P1Manager"]).read()
    print("== P1Manager",len(raw))
    print(binascii.hexlify(raw[:256]).decode())
    print(repr(raw[:400]))
