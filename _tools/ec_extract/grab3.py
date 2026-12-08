# -*- coding: utf-8 -*-
import os, re
RECON=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\recon"
B=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
def grab(key, start_pat, n, out):
    lines=open(os.path.join(RECON,key+".txt"),encoding="utf-8").read().split("\n")
    rx=re.compile(start_pat)
    for i,l in enumerate(lines):
        if rx.match(l.strip()):
            open(os.path.join(B,out),"a",encoding="utf-8").write(f"\n### {key} L{i+1} :: {start_pat}\n"+"\n".join(lines[i:i+n]))
            print(f"{out:16s} {key} L{i+1} +{n}")
            return
    print(f"{out:16s} {key} NOT FOUND {start_pat}")
# EN1992-2 additional: fatigue 6.3, min reinforcement 9.2, 4.2, 5.x
grab("EN1992-2", r"^6\.3\s+", 100, "z_1992_2.txt")
grab("EN1992-2", r"^9\.2\s+", 90, "z_1992_2.txt")
grab("EN1992-2", r"^5\.3\s+", 80, "z_1992_2.txt")
grab("EN1992-2", r"^4\.1\s+", 100, "z_1992_2.txt")
# EN1997-1 anchors
grab("EN1997-1", r"^2\.4\.2\s+", 90, "z_1997.txt")
grab("EN1997-1", r"^8\.2\s+", 130, "z_1997.txt")
grab("EN1997-1", r"^7\.3\s+", 90, "z_1997.txt")
# EN1992-3 anchors
grab("EN1992-3", r"^5\.2\s+", 90, "z_1992_3.txt")
grab("EN1992-3", r"^8\.1\s+", 90, "z_1992_3.txt")
# merge
for a,b in [("y_1992_2.txt","z_all.txt"),("y_1993.txt","z_all.txt"),("y_1997.txt","z_all.txt"),
            ("z_1992_2.txt","z_all.txt"),("z_1997.txt","z_all.txt"),("z_1992_3.txt","z_all.txt")]:
    p=os.path.join(B,a)
    if os.path.exists(p): open(os.path.join(B,b),"a",encoding="utf-8").write("\n"+open(p,encoding="utf-8").read())
print("merged ->", os.path.join(B,"z_all.txt"), os.path.getsize(os.path.join(B,"z_all.txt")))
