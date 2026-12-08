import {useEffect,useState} from 'react'
import {ArrowDownToLine,ArrowRight,BookOpen,Box,Check,Database,FileCode2,FileText,FolderOpen,Layers,Link2,ListTree,Play,Plug,UploadCloud} from 'lucide-react'
import {api,display,labels,post,projectUrl,quantity,titles,type Benchmark,type Bundle,type Catalog,type Combo,type Connection,type Page,type Row} from './domain'
import {Card, DataTable, Facts, Notice, Tabs, type Column} from './components/ui'
import {ModelView} from './ModelView'

type Base={data:Bundle;standard:string;go:(p:Page)=>void}
type ImportProps={catalog:Catalog;activate:(id:string)=>Promise<void>;busy:boolean;task:(f:()=>Promise<void>)=>void}
const flow:Page[]=['import','model','loads','report']
const descriptions=['读取方案设计师工程、截面和构件数据','核对离散节点、支座与连接方式','检查作用分类、主导作用和组合系数','汇总内力、位移和关键部位验算']
const LOAD_CASE_COLUMNS:Column<Row>[] = [
  {key:'name',header:'工况',render:r=><b>{display(r.name)}</b>},
  {key:'action_label',header:'欧标作用',render:r=>display(r.action_label??r.action??r.label)},
  {key:'midas_type',header:'MIDAS 类型',render:r=><span className="mono">{display(r.midas_type??'—')}</span>},
  {key:'psi',header:'ψ0 / ψ1 / ψ2',
   render:r=>r.psi0===undefined||r.psi0===null?'—':
     `${quantity(r.psi0,2)} / ${quantity(r.psi1,2)} / ${quantity(r.psi2,2)}`},
  {key:'gamma_q',header:'γQ',numeric:true,
   render:r=>r.gamma_q===undefined||r.gamma_q===null?'—':quantity(r.gamma_q,2)},
  {key:'analysis',header:'分析类别'},
  {key:'factor_source',header:'系数来源',render:r=><span className="muted">{display(r.factor_source)}</span>},
]
const COMBINATION_COLUMNS:Column<Combo>[] = [
  {key:'name',header:'组合',render:combo=><span className="mono">{combo.name}</span>},
  {key:'family',header:'类别'},
  {key:'leading',header:'主导作用',render:combo=>combo.leading||'—'},
  {key:'equation',header:'表达式',
   render:combo=>combo.terms.map(term=>`${term.factor} × ${term.case}`).join(' + ')},
]
const STATION_COLUMNS:Column<Benchmark['stations'][number]>[] = [
  {key:'span',header:'跨'},{key:'x_m',header:'位置',unit:'m'},{key:'m_knm',header:'弯矩',unit:'kN·m'},
  {key:'v_kn',header:'剪力',unit:'kN'},{key:'uz_mm',header:'竖向位移',unit:'mm'},
]
export function Overview({data,go}:Base){
  const p=data.project
  return <><ModelView data={data}/><div className="grid-2"><Card title="项目数据" icon={<Database/>} action={<button className="text-button" onClick={()=>go('model')}>查看模型 <ArrowRight/></button>}>
    <Facts rows={[['工程名称',p.name],['数据来源',p.source.format],['截面与材料',p.counts.sections+' 个截面 / '+p.counts.materials+' 种材料'],['配筋与钢束',p.counts.reinforcement+' 组配筋记录 / '+p.counts.tendons+' 束'],['支座与连接',p.counts.supports+' 个支座 / '+p.counts.connections+' 个连接']]}/></Card>
    <Card title="工作流程" icon={<ListTree/>}><div className="steps">{flow.map((page,i)=><button key={page} onClick={()=>go(page)}><span>{String(i+1).padStart(2,'0')}</span><div><b>{titles[page]}</b><small>{descriptions[i]}</small></div><ArrowRight/></button>)}</div></Card></div></>
}
export function ImportPage({catalog,activate,busy,task}:ImportProps){
  const [drag,setDrag]=useState(false),[dir,setDir]=useState('')
  function load(file?:File){if(file)task(async()=>{const v=await api<{id:string}>('/api/import?name='+encodeURIComponent(file.name),{method:'POST',body:file});await activate(v.id)})}
  return <><div className="grid-2"><Card title="导入计算模型" icon={<UploadCloud/>}>
    <label className={'drop '+(drag?'drag':'')} onDragOver={e=>{e.preventDefault();setDrag(true)}} onDragLeave={()=>setDrag(false)} onDrop={e=>{e.preventDefault();setDrag(false);if(!busy)load(e.dataTransfer.files[0])}}>
    <UploadCloud/><b>选择或拖入模型文件</b><small>桥博 V4 JSON 或方案迈大师工程包 · 32 MiB</small><input type="file" disabled={busy} accept=".json,.bdn" onChange={e=>{load(e.target.files?.[0]);e.target.value=''}}/></label>
    <p className="muted">方案设计师生成桥博 V4 模型后，从“构件计算 → 桥幅 → 2 静力计算”选择导出文件。</p></Card>
    <Card title="读取本机工程目录" icon={<FolderOpen/>}><form onSubmit={e=>{e.preventDefault();task(async()=>{const r=await post<{id:string}>('/api/directory',{path:dir});await activate(r.id)})}}><label>方案设计师工程目录<input required value={dir} onChange={e=>setDir(e.target.value)} placeholder="包含 .bdn 及同名工程子目录的路径"/></label><p className="muted">读取出图目录中的截面、放样表、钢束、材料和图纸证据。保留文件哈希以核对版本。</p><button className="btn primary" disabled={busy}><FolderOpen/>读取工程</button></form></Card></div>
    <Card title="可用示例" icon={<BookOpen/>}><div className="samples">{catalog.samples.map(s=><button key={s.key} disabled={busy} onClick={()=>task(async()=>{const r=await post<{id:string}>('/api/samples/'+s.key);await activate(r.id)})}><Box/><div><strong>{s.name}</strong><small>{s.source}</small></div><ArrowRight/></button>)}</div></Card>
    <Card title="本机项目库" icon={<Database/>}><div className="samples">{catalog.projects.map(p=><button key={p.id} disabled={busy} onClick={()=>task(()=>activate(p.id))}><FileCode2/><div><strong>{p.name}</strong><small>{p.filename} · {p.id.slice(0,10)}</small></div><ArrowRight/></button>)}</div></Card></>
}
export function ModelPage({data,standard,task,busy,connected,activate}:Base&Pick<ImportProps,'task'|'busy'|'activate'>&{connected:boolean}){
  const p=data.project
  const groups=Object.keys(p.counts)
  const [kind,setKind]=useState('sections'),[offset,setOffset]=useState(0),[rows,setRows]=useState<Row[]>([]),[error,setError]=useState('')
  const [member,setMember]=useState(''),[job,setJob]=useState('')
  const members=[...new Set(data.model.elements.map(e=>e.member).filter((x):x is string=>!!x))]
  const selected=member||members[0]||''
  useEffect(()=>{let live=true;setRows([]);setError('');api<{rows:Row[]}>(projectUrl(p.id,standard,'items',{kind,offset:String(offset)})).then(r=>{if(live)setRows(r.rows)}).catch(e=>{if(live)setError(e.message)});return()=>{live=false}},[p.id,standard,kind,offset])
  return <><ModelView data={data}/><Card title="构件与工程数据" icon={<Layers/>} action={<a className="text-button" href={projectUrl(p.id,standard,'model.json')}><ArrowDownToLine/>模型 JSON</a>}>
  <Tabs value={kind} options={groups.map(k=>({value:k,label:labels[k]||k,count:p.counts[k]}))}
           onChange={next=>{setKind(next);setOffset(0)}}/>
  {error&&<Notice tone="fail" items={[error]}/>}<div className="records">{rows.map((r,i)=><details key={i}><summary><span className="mono">{display(r.id??offset+i+1)}</span><b>{display(r.name??r.station_label??r.item??r.member??labels[kind])}</b><small>{display(r.type??r.grade??r.label??r.object_type??'参数')}</small></summary><pre>{JSON.stringify(r,null,2)}</pre>{kind==='sections'&&Array.isArray(r.rings)&&<a className="text-button" href={projectUrl(p.id,standard,'section.dxf',{id:String(r.id)})}>下载截面 DXF</a>}</details>)}</div>
  {!rows.length&&!error&&<p className="muted">当前没有{labels[kind]}记录。</p>}
  {p.counts[kind]>25&&<div className="pager"><button disabled={!offset} onClick={()=>setOffset(offset-25)}>上一页</button><small>{offset+1}–{Math.min(offset+25,p.counts[kind])} / {p.counts[kind]}</small><button disabled={offset+25>=p.counts[kind]} onClick={()=>setOffset(offset+25)}>下一页</button></div>}</Card>
  {((p.schema==='bridge-doctor-v4'&&members.length>0)||p.schema==='designer-directory/1')&&<Card title="MIDAS 几何比对" icon={<Box/>}>{members.length>0&&<label>选取构件<select value={selected} onChange={e=>setMember(e.target.value)}>{members.map(m=><option key={m}>{m}</option>)}</select></label>}<p className="muted">{p.schema==='designer-directory/1'?'按已识别的图纸净截面建立独立校核件，回读 Civil NX 截面特性。':'按所选构件的截面和线形生成独立几何模型。'}</p><div className="actions"><a className="btn" href={projectUrl(p.id,standard,'geometry.json',{member:selected})}>下载几何请求</a><button className="btn primary" disabled={busy||!connected} onClick={()=>task(async()=>{const v=await post<{message:string}>(projectUrl(p.id,standard,'geometry',{member:selected}));setJob(v.message)})}>在空白文档比对</button></div>{p.schema==='designer-directory/1'&&data.survey_tracks>0&&<div className="actions"><a className="btn" href={projectUrl(p.id,standard,'survey.csv')}><ArrowDownToLine/>放样表 CSV · {data.survey_tracks} 条轨迹</a><a className="btn" href={projectUrl(p.id,standard,'survey.dxf')}><ArrowDownToLine/>放样轨迹 DXF</a></div>}{job&&<p role="status">{job}</p>}</Card>}
  {p.schema==='bridge-doctor-v4'&&<Card title="转换为欧标" icon={<BookOpen/>}><p className="muted">将桥博 V4（JTG 2018）按强度等效映射至 Eurocode：材料 C50→C40/50、施工阶段荷载→规范工况、钢束三维线形/张拉、LM1 车道部署。生成新的欧标工程版本后可建模求解。</p><div className="actions"><button className="btn primary" disabled={busy} onClick={()=>task(async()=>{const v=await post<{id:string}>(projectUrl(p.id,standard,'euro-convert'),{});await activate(v.id)})}><ArrowRight/>转换为欧标工程</button></div></Card>}
  <Card title="MIDAS API 请求" icon={<FileCode2/>} action={<a className="text-button" href={projectUrl(p.id,standard,'plan.json')}>下载完整请求 <ArrowDownToLine/></a>}><Notice tone="warn" items={data.plan.blockers}/><div className="request-list">{data.plan.requests.map((r,i)=><div key={i}><code>{r.method}</code><b>{r.path}</b><span>{r.label}</span></div>)}</div></Card></>
}

export function LoadPage({data,standard,change,task,activate}:Base&{change:(s:string)=>void;task:ImportProps['task'];activate:ImportProps['activate']}){
  const rules=data.rules,[family,setFamily]=useState('全部'),[limit,setLimit]=useState(35)
  const filtered=rules.combinations.filter(c=>family==='全部'||c.family===family)
  const prof=rules.profile
  return <><Card title="设计规则" icon={<BookOpen/>}><label>计算规范<select value={standard} onChange={e=>{setFamily('全部');change(e.target.value)}}><option value="EUROCODE">Eurocodes · 公路桥</option><option>AASHTO</option><option>CHINA</option></select></label>
  {standard==='EUROCODE'?<details className="settings"><summary>{display(prof.edition)} · 编辑国家附录参数</summary><form key={data.project.id} onSubmit={e=>{e.preventDefault();const values=Object.fromEntries(new FormData(e.currentTarget));task(async()=>{const out=await post<{id:string}>(projectUrl(data.project.id,standard,'profile'),values);await activate(out.id)})}}><div className="fields">{[['national_annex','国家附录 / 项目依据'],['gamma_g_sup','γG 不利'],['gamma_g_inf','γG 有利'],['gamma_p','γP'],['xi','ξ 折减系数']].map(([k,l])=><label key={k}>{l}<input name={k} type={k==='national_annex'?'text':'number'} step="any" defaultValue={String(prof[k]??'')} placeholder="JRC 示范参数"/></label>)}<label>基本组合公式<select name="equation" defaultValue={String(prof.equation)}><option>6.10</option><option>6.10a/b</option></select></label></div><button className="btn">另存参数版本</button></form></details>:<p className="muted">采用工程文件 code_packages 中注明版本、出处的项目组合表。</p>}<Notice tone="warn" items={[...rules.errors,...rules.warnings]}/></Card>
  <Card title="荷载工况" icon={<Layers/>}><DataTable columns={LOAD_CASE_COLUMNS} rows={rules.load_cases} format={display}
                empty="待补充本项目的作用与荷载位置。"/></Card>
  <Card title={'荷载组合 · '+rules.combinations.length} icon={<ListTree/>} action={<a className="text-button" href={projectUrl(data.project.id,standard,'design.json')}>导出规则 <ArrowDownToLine/></a>}><Tabs value={family} options={['全部',...new Set(rules.combinations.map(c=>c.family))].map(v=>({value:v,label:v}))}
           onChange={next=>{setFamily(next);setLimit(35)}}/><DataTable columns={COMBINATION_COLUMNS} rows={filtered.slice(0,limit)} rowKey={combo=>combo.name}/>{filtered.length>limit&&<button className="btn" onClick={()=>setLimit(limit+100)}>显示更多组合</button>}</Card></>
}

export function ConnectionPage({info,save,busy}:{info:Connection;save:(url:string,key:string)=>Promise<void>;busy:boolean}){
  const [url,setUrl]=useState(''),[key,setKey]=useState('')
  return <div className="grid-2"><Card title="Civil NX API 设置" icon={<Plug/>}><form onSubmit={e=>{e.preventDefault();void save(url,key).then(()=>setKey(''))}}><label>Base URL<input autoComplete="off" type="url" value={url} onChange={e=>setUrl(e.target.value)} placeholder="使用本机 Civil NX 设置，或输入地址"/></label><label>MAPI-Key<input type="password" autoComplete="off" value={key} onChange={e=>setKey(e.target.value)} placeholder="使用本机设置，或输入本次会话密钥"/></label><p className="muted">手动输入的凭据仅保留在服务进程内存中。连接测试读取当前工程状态。</p><button className="btn primary" disabled={busy}><Link2/>测试连接</button></form><div className={'connection-result '+(info.connected?'ok':'')}>{info.connected?<Check/>:<Plug/>}{info.message}</div></Card><Card title="接入步骤" icon={<ListTree/>}><ol className="instructions"><li>打开 Civil NX，在“工具 → API 设置”中建立连接。</li><li>保存正在编辑的模型，为本次建模打开空白文档。</li><li>返回工作台测试连接。到“模型检查”可预览全部请求，再从“计算书”发起求解。</li></ol></Card></div>
}
export function ReportPage({data,standard,go,run,connected,busy}:Base&{run:()=>void;connected:boolean;busy:boolean}){
  const ref=data.benchmark
  const [caseName,setCase]=useState('')
  const cases=[...new Set(ref?.stations.map(x=>x.case))]
  const chosen=cases.includes(caseName)?caseName:cases[0]
  const stat=data.run?.status
  const status=stat?({complete:'分析完成',running:'求解中',failed:'运行失败',interrupted:'运行中断'}[stat]||stat):'待 MIDAS 求解'
  const url=projectUrl(data.project.id,standard,'report')
  return <><Card title="计算书与求解" icon={<FileText/>} action={<span className="status-label">{status}</span>}><p className="muted">计算书按本次项目参数编制，包含工况、组合、截面验算、结果来源及待补项目。</p><div className="actions"><a className="btn primary" href={url} target="_blank" rel="noreferrer"><BookOpen/>预览 / 打印计算书</a><a href={url+'&download=1'} className="btn"><ArrowDownToLine/>导出 HTML</a><a href={projectUrl(data.project.id,standard,'report.pdf')} className="btn"><FileText/>LaTeX 计算书 PDF</a><button className="btn" onClick={connected?run:()=>go('connection')} disabled={busy||stat==='running'||(connected&&data.plan.blockers.length>0)}><Play/>{connected?'调用 MIDAS 分析':'配置 MIDAS 连接'}</button></div><Notice tone="warn" items={[...(data.run?.message?[data.run.message]:[]),...data.plan.blockers]}/>
  {stat==='complete'&&<p><a href={projectUrl(data.project.id,standard,'results.json')}>下载求解记录 · {data.table_names.length} 份结果表 / {data.image_count} 张图片</a></p>}</Card>
  {ref&&<Card title="独立纵梁对算" icon={<Box/>}><p className="muted">{ref.method}。{ref.scope}</p><label>查看工况或组合<select value={chosen} onChange={e=>setCase(e.target.value)}>{cases.map(c=><option key={c}>{c}</option>)}</select></label><DataTable columns={STATION_COLUMNS} rows={ref.stations.filter(r=>r.case===chosen)} format={display}
                empty="该工况暂无结果。"/></Card>}
  <Card title="验算覆盖范围" icon={<ListTree/>}><div className="records">{data.rules.coverage.map((c,i)=><details key={i}><summary><b>{display(c.item)}</b><small>{display(c.status)}</small></summary><p>{display(c.detail)}</p></details>)}</div></Card></>
}
