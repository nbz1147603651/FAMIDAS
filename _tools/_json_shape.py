import json,sys
p=sys.argv[1]
d=json.load(open(p,encoding="utf-8"))
def walk(o,pre="",depth=0,out=None):
    if out is None: out=[]
    if depth>2: return out
    if isinstance(o,dict):
        for k,v in o.items():
            t=type(v).__name__
            n=len(v) if isinstance(v,(list,dict)) else ""
            out.append("%s%s <%s %s>"%(pre,k,t,n))
            if depth<2: walk(v,pre+"  ",depth+1,out)
    elif isinstance(o,list) and o:
        out.append("%s[0] %s"%(pre,type(o[0]).__name__))
        if isinstance(o[0],dict):
            out.append("%s  keys=%s"%(pre,list(o[0].keys())[:25]))
    return out
print("\n".join(walk(d)[:120]))
