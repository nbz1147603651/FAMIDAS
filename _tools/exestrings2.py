import re
for name in ("bridgeDesigner.exe","DB4BridgeDesigner\\DB4BridgeDesigner.exe"):
    p = r"D:\Program Files\Tonghao\方案设计师V2026企业版" + "\\" + name
    raw = open(p,"rb").read()
    print("="*70); print(name, len(raw))
    asc = set(m.group(0).decode("ascii") for m in re.finditer(rb"[\x20-\x7e]{6,}", raw))
    pats = ("-export","/export","--export","export","Export","-batch","/batch","--batch","Usage","usage:","cmdline","CommandLine","GetCommandLine","argv","-o ","--out","json","JSON","V4","silent","headless","/s","-s")
    hits = sorted(s for s in asc if any(k in s for k in pats))
    for s in hits[:60]:
        print("   ", s[:150])
    print("   total hits", len(hits))
