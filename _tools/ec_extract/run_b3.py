# -*- coding: utf-8 -*-
import os, sys, re
sys.path.insert(0, r"D:\VScode_mac\FAMIDAS\_tools\ec_extract")
from win import windows
B = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
# 1) materials: 3.1.3 Ecm, 3.1.6/3.1.7, 3.2.3/3.2.4/3.2.7
windows("EN1992-1-1", [
  (r"^3\.1\.3 Elastic deformation",2,46),
  (r"^3\.1\.6 Design compressive and tensile strengths",2,40),
  (r"^3\.2\.3 Strength",2,34),
], out=os.path.join(B,"w_1992_mat.txt"))
# 2) section 5.8 / 5.10 prestressing
windows("EN1992-1-1", [
  (r"^5\.8\.3 Simplified criteria",4,60),
  (r"^5\.10\.1 General",2,120),
], out=os.path.join(B,"w_1992_pre.txt"))
# 3) 6.1 bending, 6.2.2, 6.2.3
windows("EN1992-1-1", [
  (r"^6\.1 Bending with or without axial force",2,60),
  (r"^6\.2\.2 Members not requiring design shear reinforcement",2,70),
  (r"^6\.2\.3 Members requiring design shear reinforcement",2,70),
], out=os.path.join(B,"w_1992_shear.txt"))
# 4) torsion 6.3, punching 6.4
windows("EN1992-1-1", [
  (r"^6\.3\.1 General",2,95),
  (r"^6\.4\.2 Load distribution and basic control perimeter",2,110),
], out=os.path.join(B,"w_1992_tors_punch.txt"))
# 5) crack control 7.3, deflection 7.4
windows("EN1992-1-1", [
  (r"^7\.3 Control of cracking",2,80),
  (r"^7\.4 Deflections",2,70),
], out=os.path.join(B,"w_1992_sls.txt"))
# 6) detailing 8.2/8.3/8.4
windows("EN1992-1-1", [
  (r"^8\.2 Minimum reinforcement areas",2,45),
  (r"^8\.3 Anchorage length",2,60),
  (r"^8\.4 Lap length",2,40),
], out=os.path.join(B,"w_1992_det.txt"))
print("done")
