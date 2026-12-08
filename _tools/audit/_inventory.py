import os

root = r'D:\VScode_mac\FAMIDAS\famidas'
rows = []
for dp, dn, fn in os.walk(root):
    if '__pycache__' in dp:
        continue
    rel = os.path.relpath(dp, root).replace(os.sep, '/')
    py = [f for f in fn if f.endswith('.py')]
    lines = 0
    for f in py:
        lines += len(open(os.path.join(dp, f), encoding='utf-8', errors='replace').read().splitlines())
    if py:
        doc = ''
        p = os.path.join(dp, '__init__.py')
        if os.path.exists(p):
            t = open(p, encoding='utf-8').read().splitlines()
            doc = (t[0] if t else '').strip('"')
        rows.append((rel or '.', len(py), lines, doc))

total = 0
for r in sorted(rows):
    total += r[2]
    print('%-26s %3d files %6d lines  %s' % (r[0], r[1], r[2], r[3][:62]))
print('TOTAL', total)
