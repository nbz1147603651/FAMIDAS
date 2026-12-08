# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r"D:\VScode_mac\FAMIDAS\_tools\ec_extract")
from win import windows
B = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
windows("EN1991-1-5", [(r"^6\.1\.3 Uniform temperature component",2,210)], out=os.path.join(B,"w_1991_1_5_bridge.txt"))
