# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, r"D:\VScode_mac\FAMIDAS\_tools\ec_extract")
from win import windows
B = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
JOBS = [
 ("EN1991-2", [(r"^4\.6\.1 General",2,34)], "w_1991_2b.txt"),
 ("EN1991-2", [(r"4\.4\.4 Wind actions|4\.4\.5 Thermal",3,14)], "w_1991_2c.txt"),
 ("EN1991-1-5", [(r"^5\.1 General",2,130)], "w_1991_1_5.txt"),
 ("EN1990_NA", [(r".",0,400)], "w_1990_na.txt"),
]
for key, anch, out in JOBS:
    windows(key, anch, out=os.path.join(B,out))
