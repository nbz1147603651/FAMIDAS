import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
m=d["modelList"][0]
def shape(o,pre="",depth=0,out=None,maxd=4):
    if out is None: out=[]
    if depth>maxd: return out
    if isinstance(o,dict):
        for k,v in list(o.items())[:14]:
            t=type(v).__name__; n=len(v) if isinstance(v,(list,dict)) else (repr(v)[:60] if not isinstance(v,str) else repr(v)[:60])
            out.append("%s%s <%s %s>"%(pre,k,t,n))
            shape(v,pre+"  ",depth+1,out,maxd)
    elif isinstance(o,list) and o:
        out.append("%s[0] %s len=%d"%(pre,type(o[0]).__name__,len(o)))
        shape(o[0],pre+"  ",depth+1,out,maxd)
    return out
for key in ("sectionList","materialDefine","tendons","constructionList","calcInfo","generalInfo"):
    print("### %s"%key)
    print("\n".join(shape(m.get(key),"  ",0,[],3)[:40]))
print("### bridgeModel.beamGJGroup")
print("\n".join(shape(m["bridgeModel"]["beamGJGroup"],"  ",0,[],4)[:60]))
