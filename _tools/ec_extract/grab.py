# -*- coding: utf-8 -*-
import os, re
RECON=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\recon"
B=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
def grab(key, start_pat, n, out):
    lines=open(os.path.join(RECON,key+".txt"),encoding="utf-8").read().split("\n")
    rx=re.compile(start_pat)
    for i,l in enumerate(lines):
        if rx.match(l.strip()):
            txt="\n".join(lines[i:i+n])
            open(os.path.join(B,out),"w",encoding="utf-8").write(f"### {key} L{i+1} :: {start_pat}\n"+txt)
            print(f"{out:26s} L{i+1} +{n}")
            return i+1
    print(f"{out:26s} NOT FOUND {start_pat}")
    return None
grab("EN1992-1-1", r"^3\.1\.3\s+Elastic deformation", 95, "x1_ecm.txt")
grab("EN1992-1-1", r"^3\.2\.3\s+Strength", 125, "x2_steel.txt")
grab("EN1992-1-1", r"^5\.10\.1\s+General", 150, "x3_prestress.txt")
grab("EN1992-1-1", r"^6\.1\s+Bending", 130, "x4_bending.txt")
grab("EN1992-1-1", r"^6\.2\.1\s+General", 175, "x5_shear.txt")
grab("EN1992-1-1", r"^6\.3\.1\s+General", 130, "x6_torsion.txt")
grab("EN1992-1-1", r"^6\.4\.2\s+Load distribution", 520, "x7_punch.txt")
grab("EN1992-1-1", r"^7\.2\s+Stress limitation", 130, "x8_stress.txt")
grab("EN1992-1-1", r"^7\.3\s+Crack control", 400, "x9_crack.txt")
grab("EN1992-1-1", r"^7\.4\s+.*Deflection control", 215, "x10_defl.txt")
grab("EN1992-1-1", r"^8\.2\s+Spacing of bars", 330, "x11_det.txt")
grab("EN1992-1-1", r"^9\.2\s+", 130, "x12_minmax.txt")
