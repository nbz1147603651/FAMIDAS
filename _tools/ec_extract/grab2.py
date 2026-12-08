# -*- coding: utf-8 -*-
import os, re
RECON=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\recon"
B=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
def grab(key, start_pat, n, out, prepend=""):
    lines=open(os.path.join(RECON,key+".txt"),encoding="utf-8").read().split("\n")
    rx=re.compile(start_pat)
    for i,l in enumerate(lines):
        if rx.match(l.strip()):
            open(os.path.join(B,out),"a",encoding="utf-8").write(f"\n### {key} L{i+1} :: {start_pat}\n"+"\n".join(lines[i:i+n]))
            print(f"{out:22s} L{i+1} +{n}")
            return i+1
    print(f"{out:22s} NOT FOUND {start_pat}")
    return None
# merged EN1992-1-1 leftovers
for f in ["x2_steel.txt","x3_prestress.txt","x4_bending.txt","x6_torsion.txt","x8_stress.txt","x11_det.txt"]:
    p=os.path.join(B,f)
    if os.path.exists(p):
        open(os.path.join(B,"x_merge.txt"),"a",encoding="utf-8").write("\n"+open(p,encoding="utf-8").read())
# EN1992-2 (bridges) key anchors
grab("EN1992-2", r"^4\.2\s+", 120, "y_1992_2.txt")
grab("EN1992-2", r"^7\.1\s+", 160, "y_1992_2.txt")
grab("EN1992-2", r"^8\.1\s+", 150, "y_1992_2.txt")
grab("EN1992-2", r"^9\.1\s+", 160, "y_1992_2.txt")
grab("EN1992-2", r"^6\.1\s+", 120, "y_1992_2.txt")
grab("EN1992-2", r"^5\.5\s+", 110, "y_1992_2.txt")
# EN1992-3
grab("EN1992-3", r"^6\.1\s+", 200, "y_1992_3.txt")
grab("EN1992-3", r"^7\.1\s+", 120, "y_1992_3.txt")
# EN1993-1-1
grab("EN1993-1-1", r"^6\.2\.1\s+", 170, "y_1993.txt")
grab("EN1993-1-1", r"^6\.3\.1\s+", 90, "y_1993.txt")
grab("EN1993-1-1", r"^6\.4\.1\s+", 70, "y_1993.txt")
# EN1997-1
grab("EN1997-1", r"^8\.1\s+", 120, "y_1997.txt")
grab("EN1997-1", r"^7\.2\s+", 120, "y_1997.txt")
grab("EN1997-1", r"^9\.2\s+", 90, "y_1997.txt")
print("OK")
