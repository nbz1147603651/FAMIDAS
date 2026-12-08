# -*- coding: utf-8 -*-
import os
RECON=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\recon"
B=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
lines=open(os.path.join(RECON,"EN1992-1-1.txt"),encoding="utf-8").read().split("\n")
open(os.path.join(B,"x5b_shear63.txt"),"w",encoding="utf-8").write("\n".join(lines[2545:2680]))
# 8.4 anchorage + 8.5 lap
open(os.path.join(B,"x11b_det.txt"),"w",encoding="utf-8").write("\n".join(lines[4778:5000]))
print("ok")
