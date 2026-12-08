import os
import re

d = r'D:\VScode_mac\FAMIDAS\_tools\ec_extract\pages\EN1992-1-1'

# G1 punching: what does the standard say limits the shear stress at a
# punching perimeter?  Look for the "0,5" limit and the beta factor.
for f in sorted(os.listdir(d)):
    t = open(os.path.join(d, f), encoding='utf-8', errors='replace').read()
    if '6.47' in t or '(6.48)' in t:
        i = t.find('(6.48)')
        if i > 0:
            print('===', f, ' (6.48) ===')
            print(t[max(0, i - 900):i + 700])
            print()
