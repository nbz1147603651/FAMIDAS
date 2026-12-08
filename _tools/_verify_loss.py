import os, re, collections
from bs4 import BeautifulSoup
root = r"D:\VScode_mac\FAMIDAS\midas-help"
NAV_RE = re.compile(r"prevupnext|pagination|nav_?bar|breadcrumb", re.I)

def body_text_len(html):
    soup = BeautifulSoup(html, "lxml")
    for t in soup.find_all(["script","style","head","noscript"]):
        t.decompose()
    return len(re.sub(r"\s","", soup.get_text()))

def nav_removed_len(html):
    soup = BeautifulSoup(html, "lxml")
    for t in soup.find_all(["script","style","head","noscript"]):
        t.decompose()
    total = 0
    for el in soup.find_all(True):
        cls = " ".join(el.get("class") or []) if isinstance(getattr(el,"attrs",None), dict) else ""
        if cls and NAV_RE.search(cls):
            total += len(re.sub(r"\s","", el.get_text()))
    return total

report = []
for prod in ("CivilNX","CivilDesigner","GSD","PBIM"):
    p = os.path.join(root, prod)
    low_ratio, tiny, navbig = [], [], []
    obj_pages, frameset_pages, chm_inside = [], [], []
    for dirpath, _d, files in os.walk(p):
        for f in files:
            fp = os.path.join(dirpath, f)
            low = f.lower()
            if low.endswith(".chm"):
                chm_inside.append(os.path.relpath(fp,p))
            if not low.endswith((".htm",".html")):
                continue
            raw = open(fp,"rb").read()
            m = re.search(rb"charset\s*=\s*[\"\']?([A-Za-z0-9_\-]+)", raw[:8000], re.I)
            enc = m.group(1).decode("ascii","ignore").lower() if m else ""
            cands = ["gb18030"] if enc in ("gb2312","gbk","gb18030","cp936") else (["utf-8","gb18030","cp1252"] if enc in ("","windows-1252","iso-8859-1","latin1") else [enc,"gb18030","cp1252"])
            html = None
            for c in cands:
                try:
                    html = raw.decode(c); break
                except Exception:
                    continue
            if html is None:
                html = raw.decode("gb18030","replace")
            if re.search(r"<object", html, re.I):
                obj_pages.append(os.path.relpath(fp,p))
            if re.search(r"<frameset", html, re.I):
                frameset_pages.append(os.path.relpath(fp,p))
            exp = body_text_len(html)
            mdp = os.path.splitext(fp)[0] + ".md"
            if not os.path.exists(mdp):
                continue
            md = open(mdp, encoding="utf-8").read()
            # 去掉固定头部（标题 + 来源页面/目录位置）
            body = md.split("\n")
            keep = [l for l in body if not l.startswith("- 来源页面:") and not l.startswith("- 目录位置:")]
            mdlen = len(re.sub(r"\s","", "\n".join(keep)))
            if exp > 200 and mdlen < 0.5*exp:
                low_ratio.append((os.path.relpath(fp,p), exp, mdlen))
            if mdlen < 50:
                tiny.append((os.path.relpath(fp,p), exp, mdlen))
            nl = nav_removed_len(html)
            if nl > 200:
                navbig.append((os.path.relpath(fp,p), nl))
    print("="*60)
    print(prod)
    print("  low ratio (<50%% of html text): %d" % len(low_ratio))
    for x in low_ratio[:12]: print("     ", x)
    print("  md < 50 chars: %d" % len(tiny))
    for x in tiny[:12]: print("     ", x)
    print("  pages with >200 chars in nav-class blocks: %d" % len(navbig))
    for x in navbig[:8]: print("     ", x)
    print("  pages containing <object>: %d  %s" % (len(obj_pages), obj_pages[:6]))
    print("  frameset pages: %d  %s" % (len(frameset_pages), frameset_pages[:6]))
    print("  nested .chm files: %d  %s" % (len(chm_inside), chm_inside[:6]))
