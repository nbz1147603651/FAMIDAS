import {useId,useMemo,useState} from 'react'
import {Box,Maximize2,Minus,Plus,RotateCcw,X,ScanLine} from 'lucide-react'
import type {Bundle,Node,Section} from './domain'

function SectionDrawing({section}:{section?:Section}){
  const rings=section?.rings?.filter(r=>r.points.length>2)??[]
  if(!rings.length) return null
  const points=rings.flatMap(r=>r.points), ys=points.map(p=>p[0]), zs=points.map(p=>p[1])
  const lo=Math.min(...ys),hi=Math.max(...ys),floor=Math.min(...zs),top=Math.max(...zs)
  const scale=Math.min(106/(hi-lo||1),55/(top-floor||1))
  const path=rings.map(r=>r.points.map((p,i)=>(i?'L':'M')+((p[0]-(hi+lo)/2)*scale+69)+' '+(15+(top-p[1])*scale)).join(' ')+' Z').join(' ')
  return <div className="cross-section"><svg viewBox="0 0 138 87" aria-label="导入截面轮廓"><path d={path} fill="#24516c" stroke="#a1d6e8" strokeWidth="1.3" fillRule="evenodd"/><path d="M15 76 H123 M15 73v6 M123 73v6" stroke="#718ba1"/></svg><span>{section?.name} · {(hi-lo).toFixed(2)} m</span></div>
}

export function ModelView({data}:{data:Bundle}){
  const [mode,setMode]=useState<'iso'|'elevation'>('iso')
  const [mesh,setMesh]=useState(true),[full,setFull]=useState(false),[zoom,setZoom]=useState(1)
  const [member,setMember]=useState('')
  const uid=useId().replace(/:/g,'')
  const {model,project}=data
  const members=useMemo(()=>[...new Set(model.elements.map(e=>e.member).filter((m):m is string=>!!m))],[model])
  const active=members.includes(member)?member:members[0]
  const elements=model.elements.filter(e=>!active||e.member===active)
  const ids=new Set(elements.flatMap(e=>[e.i,e.j]))
  const nodes=model.nodes.filter(n=>ids.has(n.id))
  const lookup=new Map(nodes.map(n=>[n.id,n]))
  const sections=new Map(model.sections.map(s=>[s.id,s]))
  const iso=mode==='iso'
  const length=project.spans.reduce((a,b)=>a+b,0)
  const map=(x:number,y:number,z:number)=>[x+(iso?y*.7:0),-z+(iso?-.115*x-.46*y:0)]
  const extents=nodes.map(n=>map(n.x,n.y,n.z))
  const minX=Math.min(...extents.map(p=>p[0])),maxX=Math.max(...extents.map(p=>p[0]))
  const minY=Math.min(...extents.map(p=>p[1])),maxY=Math.max(...extents.map(p=>p[1]))
  const scale=Math.min(800/(maxX-minX||1),150/(maxY-minY||1))*zoom
  const position=(x:number,y:number,z:number):[number,number]=>{const p=map(x,y,z);return [485+(p[0]-(minX+maxX)/2)*scale,128+(p[1]-(minY+maxY)/2)*scale]}
  const xy=(n:Node,y=0,z=0)=>position(n.x,n.y+y,n.z+z)
  const str=(p:number[])=>p.join(',')
  const segments=elements.flatMap(e=>{
    const a=lookup.get(e.i),b=lookup.get(e.j)
    if(!a||!b)return []
    const s=sections.get(e.section)
    const w=s?.width_m,h=s?.height_m
    if(!w||!h||s?.type!=='rectangle')return [<line key={e.id} x1={xy(a)[0]} y1={xy(a)[1]} x2={xy(b)[0]} y2={xy(b)[1]} stroke="#addef2" strokeWidth="2"><title>{'梁单元 '+e.id}</title></line>]
    const top=[xy(a,-w/2,h/2),xy(b,-w/2,h/2),xy(b,w/2,h/2),xy(a,w/2,h/2)]
    const web=[top[0],top[1],xy(b,-w/2,-h/2),xy(a,-w/2,-h/2)]
    return [<g key={e.id} stroke={mesh?'#9bd9f0':'#75b9d5'} strokeWidth=".95"><title>{'梁单元 '+e.id+' · '+s.name}</title><polygon points={web.map(str).join(' ')} fill="#1b4565"/><polygon points={top.map(str).join(' ')} fill="#325f7a"/><line x1={xy(a,-w/2,0)[0]} y1={xy(a,-w/2,0)[1]} x2={xy(b,-w/2,0)[0]} y2={xy(b,-w/2,0)[1]} stroke="#507c96"/></g>]
  })
  const supportNodes=model.supports.map(s=>({s,n:lookup.get(Number(s.node))})).filter(v=>v.n)
  const section=sections.get(elements[0]?.section)
  return <section className={'preview '+(full?'expanded':'')} onKeyDown={e=>{if(e.key==='Escape')setFull(false)}}>
    <div className="blueprint"><div className="canvas-header"><div><span className="canvas-dot"/><b>模型预览</b></div><div className="canvas-tools">
      {members.length>1&&<select aria-label="预览子模型" value={active} onChange={e=>setMember(e.target.value)}>{members.map(m=><option key={m}>{m}</option>)}</select>}
      <button title="切换轴测或立面" onClick={()=>setMode(iso?'elevation':'iso')}><Box size={15}/><span>{iso?'轴测':'立面'}</span></button>
      <button title="显示或隐藏节点" aria-pressed={mesh} onClick={()=>setMesh(!mesh)}><ScanLine size={15}/></button>
      <button title="缩小" disabled={zoom<=.65} onClick={()=>setZoom(z=>Math.max(.65,z-.2))}><Minus size={15}/></button>
      <button title="放大" disabled={zoom>=1.8} onClick={()=>setZoom(z=>Math.min(1.8,z+.2))}><Plus size={15}/></button>
      {zoom!==1&&<button title="还原视图" onClick={()=>setZoom(1)}><RotateCcw size={14}/></button>}
      <button title={full?'关闭放大视图':'展开画布'} onClick={()=>setFull(!full)}>{full?<X size={16}/>:<Maximize2 size={15}/>}</button>
    </div></div>
    <svg className="bridge-drawing" viewBox="0 0 960 280" role="img" aria-label={project.name+' 主梁几何和支座示意'}>
      <defs><pattern id={uid+'hatch'} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><line y2="5" stroke="#6392a9" strokeWidth="1"/></pattern></defs>
      {segments}
      {mesh&&nodes.length<1000&&nodes.map(n=><circle key={n.id} cx={xy(n)[0]} cy={xy(n)[1]} r="1.75" fill="#d9effb"><title>{'节点 '+n.id+' · '+n.x.toFixed(3)+' m'}</title></circle>)}
      {supportNodes.map(({s,n},i)=>{const [x,y]=xy(n!,0,-(section?.height_m||0)/2);return <g key={i} transform={`translate(${x},${y+3})`}><path d="M0 0 l-8 14 h16z M-14 17h28" stroke="#b6dfea" fill="#32526a"/><rect x="-14" y="18" width="28" height="6" fill={'url(#'+uid+'hatch)'}/><text y="40" textAnchor="middle">{s.name?.split(' ')[0]||'支点 '+(i+1)}</text></g>})}
      {project.schema==='famidas/1'&&project.spans.length<15&&project.spans.map((l,i)=>{const x=project.spans.slice(0,i).reduce((a,b)=>a+b,0),a=position(x,0,0),b=position(x+l,0,0);return <g key={i} stroke="#7596ac"><path d={`M${a[0]},${a[1]-34} v-19 M${b[0]},${b[1]-34} v-19 M${a[0]},${a[1]-45} L${b[0]},${b[1]-45}`} fill="none" strokeWidth=".8"/><text x={(a[0]+b[0])/2} y={(a[1]+b[1])/2-51} textAnchor="middle" stroke="none">{l.toFixed(2)} m</text></g>})}
    </svg>
    <div className="axis" aria-hidden="true"><svg viewBox="0 0 62 54"><g fill="none" strokeWidth="1.6"><path d="M13 40H48" stroke="#ef9a87"/><path d="M13 40V8" stroke="#77bcfc"/><path d="M13 40l20-15" stroke="#71c6a4"/></g><text x="51" y="43">X</text><text x="9" y="9">Z</text><text x="34" y="25">Y</text></svg></div>
    <SectionDrawing section={section}/><div className="canvas-caption">{iso?'轴测投影':'纵向立面'} · {active||'梁系'} · m</div></div>
    <div className="metrics">{[['跨径布置',length?project.spans.join(' + '):'分构件','m'],['节点',project.counts.nodes,''],['梁单元',project.counts.elements,''],['设计规范',data.rules.standard==='EUROCODE'?'Eurocodes':data.rules.standard,'']].map(([k,v,u])=><div key={k}><span>{k}</span><strong>{v} <small>{u}</small></strong></div>)}</div>
  </section>
}
