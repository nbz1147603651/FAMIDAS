# -*- coding: utf-8 -*-
import re, os
RECON=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\recon"
pats = ["3.1.3","3.2.3","3.2.7","5.5.4","6.1 ","6.4.5","6.4.6","7.2","7.3","7.4","8.1 ","8.2","8.3","8.4","9.2","5.10.2","5.10.3","6.4.2","6.4.3","6.4.4"]
for key in ["EN1992-1-1"]:
    lines=open(os.path.join(RECON,key+".txt"),encoding="utf-8").read().split("\n")
    print("=====",key)
    for i,l in enumerate(lines):
        s=l.strip()
        for pt in pats:
            if s.startswith(pt):
                print(f"  L{i+1:5d}  {s[:95]}")
                break
