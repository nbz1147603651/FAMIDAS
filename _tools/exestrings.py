import re, sys
p = r"D:\Program Files\Tonghao\方案设计师V2026企业版\ThBatchPlot.exe"
raw = open(p, "rb").read()
print("size", len(raw))
# ASCII strings
asc = [m.group(0).decode("ascii") for m in re.finditer(rb"[\x20-\x7e]{5,}", raw)]
u16 = []
for m in re.finditer(rb"(?:[\x20-\x7e]\x00){4,}", raw):
    u16.append(m.group(0).decode("utf-16-le", "ignore"))
kw = ("batch","Batch","BATCH","plot","Plot","export","Export","json","JSON","V4","usage","Usage","-","/","cmd","arg","Arg","桥博","出图")
print("--- ascii hits ---")
for s in asc:
    if any(k in s for k in ("batch","Batch","BATCH","export","Export","json","JSON","V4","usage","Usage","cmdline","CommandLine","-o","--")):
        print("  ", s[:160])
print("--- utf16 hits ---")
for s in u16:
    if any(k in s for k in ("batch","Batch","export","Export","json","JSON","V4","usage","Usage","桥博","出图","批量")):
        print("  ", s[:160])
print("counts ascii=", len(asc), "utf16=", len(u16))
