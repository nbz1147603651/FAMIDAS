/** Hydrology module pages: project inputs, staged execution, results and report. */
import {useCallback,useEffect,useState} from 'react'
import {FileDown,FileText,Play,RefreshCw,RotateCcw,ShieldCheck,Square,Trash2,Waves} from 'lucide-react'
import {Card, Chip, DataTable, Notice, Tabs, verdictOf, type Column} from '../components/ui'
import {display} from '../domain'
import {
  BASEFLOW_LABELS,CHECK_LABELS,EVIDENCE_LABELS,PARAMETER_SOURCE_LABELS,PATH_STATUS_LABELS,
  REVIEW_STATUS_LABELS,STAGE_TITLES,STATUS_LABELS,buildConfig,hydroDelete,hydroGet,hydroPost,
  initialDraft,type HydroDraft,type HydroEnv,type HydroProject,type HydroProjectRow,type HydroResults,
  type HydroRow,type HydroRun,
} from './hydroDomain'

type Tab = 'project'|'run'|'report'

function Field({label,children}:{label:string;children:React.ReactNode}){
  return <label>{label}{children}</label>
}

function EnvPanel({env,onRefresh,busy}:{env:HydroEnv|null;onRefresh:()=>void;busy:boolean}){
  const [open,setOpen]=useState(false)
  const total=env?env.tools.length:0
  const ok=env?env.tools.filter(tool=>tool.ok).length:0
  const missing=env?env.stages.missing.length:0
  const errors=env?Object.keys(env.stages.errors).length:0
  return <Card title="本机工具链" icon={<Waves/>} action={
    <div className="hydro-env-actions">
      <button className="text-button" onClick={()=>setOpen(!open)} aria-expanded={open}>{open?'收起明细':'展开明细'}</button>
      <button className="text-button" disabled={busy} onClick={onRefresh}><RefreshCw/>重新检测</button>
    </div>}>
    {!env && <p className="muted">正在检测 QGIS / GRASS / HEC-HMS / LaTeX…</p>}
    {env && <>
      <div className="hydro-summary">
        <Chip verdict={ok===total?'ok':'fail'}>工具 {ok} / {total} 可用</Chip>
        <Chip verdict={missing?'warn':'ok'}>已实现阶段 {env.stages.available.length} / {env.stages.order.length}</Chip>
        <Chip>GRASS 算法 {env.grass_algorithms.length} 个</Chip>
        {env.problems.length>0 && <Chip verdict="fail">{env.problems.length} 项环境问题</Chip>}
        {errors>0 && <Chip verdict="fail">{errors} 个阶段组导入失败</Chip>}
      </div>
      <Notice items={env.problems}/>
      {open && <>
        <div className="table-scroll"><table className="hydro-env"><thead><tr><th>工具</th><th>版本</th><th>路径</th><th>状态</th></tr></thead>
          <tbody>{env.tools.map(tool=><tr key={tool.name}>
            <td>{tool.name}</td><td>{display(tool.version)}</td>
            <td className="mono">{display(tool.path)}</td><td>{tool.ok?'可用':'缺失'}</td></tr>)}</tbody></table></div>
        {missing>0 && <p className="muted">尚未实现：{env.stages.missing.map(s=>STAGE_TITLES[s]||s).join('、')}</p>}
        <Notice items={Object.entries(env.stages.errors).map(([k,v])=>`${k}：${v}`)}/>
      </>}
    </>}
  </Card>
}

function ProjectForm({draft,setDraft,onSave,busy}:{draft:HydroDraft;setDraft:(d:HydroDraft)=>void;onSave:()=>void;busy:boolean}){
  const set = (key:keyof HydroDraft,value:string) => setDraft({...draft,[key]:value})
  return <Card title="新建 / 更新水文项目" icon={<FileText/>}>
    <form className="hydro-form" onSubmit={e=>{e.preventDefault();onSave()}}>
      <fieldset><legend>项目与输入</legend><div className="fields">
        <Field label="项目 ID（字母数字下划线）"><input required value={draft.projectId} onChange={e=>set('projectId',e.target.value)} pattern="[A-Za-z0-9_.\-]{1,64}"/></Field>
        <Field label="项目名称"><input value={draft.name} onChange={e=>set('name',e.target.value)} placeholder="Foča–Hum 桥位水文"/></Field>
        <Field label="目标坐标系（留空则沿用 DEM）"><input value={draft.crs} onChange={e=>set('crs',e.target.value)} placeholder="EPSG:32633"/></Field>
        <Field label="河网阈值 km²"><input type="number" step="any" value={draft.threshold} onChange={e=>set('threshold',e.target.value)}/></Field>
        <Field label="水文工作分辨率 m（留空=原分辨率）"><input type="number" step="any" value={draft.workingRes} onChange={e=>set('workingRes',e.target.value)}/></Field>
        <Field label="出口吸附半径 m"><input type="number" step="any" value={draft.snapMax} onChange={e=>set('snapMax',e.target.value)}/></Field>
      </div>
      <Field label="DEM 路径（每行一个本机 GeoTIFF）"><textarea required rows={3} value={draft.demText} onChange={e=>set('demText',e.target.value)} placeholder="D:/FOCA_Hydrology/00_Source/dem_01.tif"/></Field>
      <Field label="桥位 CSV（含表头；留空则使用下方文件路径）"><textarea rows={4} value={draft.bridgesText} onChange={e=>set('bridgesText',e.target.value)} placeholder={'bridge_id,x,y,crs,active,outlet_role\nM2,500000,4800000,EPSG:32633,1,tributary'}/></Field>
      <Field label="或桥位 CSV 文件路径"><input value={draft.bridgesFile} onChange={e=>set('bridgesFile',e.target.value)} placeholder="D:/FOCA_Hydrology/00_Source/bridges.csv"/></Field>
      </fieldset>

      <fieldset><legend>设计降雨</legend><div className="fields">
        <Field label="雨量来源"><select value={draft.rainMode} onChange={e=>set('rainMode',e.target.value as HydroDraft['rainMode'])}><option value="formula">公式 P=a·T^b·D^c·系数</option><option value="explicit">直接给每个 T×D 的总雨量</option></select></Field>
        <Field label="重现期（年，逗号分隔）"><input required value={draft.periods} onChange={e=>set('periods',e.target.value)}/></Field>
        <Field label="历时（min，逗号分隔）"><input required value={draft.durations} onChange={e=>set('durations',e.target.value)}/></Field>
        <Field label="雨量步长 min"><input required type="number" value={draft.dtMin} onChange={e=>set('dtMin',e.target.value)}/></Field>
      </div>
      {draft.rainMode==='formula' ? <div className="fields">
        <Field label="a"><input required type="number" step="any" value={draft.fA} onChange={e=>set('fA',e.target.value)}/></Field>
        <Field label="b_T"><input required type="number" step="any" value={draft.fBT} onChange={e=>set('fBT',e.target.value)}/></Field>
        <Field label="b_D"><input required type="number" step="any" value={draft.fBD} onChange={e=>set('fBD',e.target.value)}/></Field>
        <Field label="增量系数（只乘一次）"><input type="number" step="any" value={draft.fFactor} onChange={e=>set('fFactor',e.target.value)}/></Field>
      </div> : <Field label="总雨量表（每行：T,D,mm）"><textarea required rows={4} value={draft.depthsText} onChange={e=>set('depthsText',e.target.value)} placeholder={'100,360,220.08\n500,360,292.62'}/></Field>}
      </fieldset>

      <fieldset><legend>产流与汇流（DEM 不能决定这些，必须给出来源）</legend><div className="fields">
        <Field label="CN"><input required type="number" step="any" value={draft.cn} onChange={e=>set('cn',e.target.value)}/></Field>
        <Field label="CN 来源说明"><input required value={draft.cnSource} onChange={e=>set('cnSource',e.target.value)} placeholder="历史基线 Rev.0 / 土地覆盖查表"/></Field>
        <Field label="直接连通不透水 %"><input type="number" step="any" value={draft.impervious} onChange={e=>set('impervious',e.target.value)}/></Field>
        <Field label="PRF"><input required type="number" step="any" value={draft.prf} onChange={e=>set('prf',e.target.value)}/></Field>
        <Field label="Lag 来源"><select value={draft.lagMode} onChange={e=>set('lagMode',e.target.value as HydroDraft['lagMode'])}><option value="table">逐桥 Lag 表</option><option value="tc_formula">Tc 公式 × 系数（标记为未率定）</option></select></Field>
        {draft.lagMode==='tc_formula' && <>
          <Field label="Tc 方法"><select value={draft.tcMethod} onChange={e=>set('tcMethod',e.target.value)}><option value="kirpich">Kirpich</option><option value="bransby_williams">Bransby-Williams</option><option value="usbr">USBR</option><option value="custom">自定义</option></select></Field>
          <Field label="Lag 系数"><input type="number" step="any" value={draft.lagFactor} onChange={e=>set('lagFactor',e.target.value)}/></Field>
        </>}
      </div>
      {draft.lagMode==='table' && <Field label="Lag 表（每行：桥位ID,分钟）"><textarea required rows={4} value={draft.lagText} onChange={e=>set('lagText',e.target.value)} placeholder={'M2,109\nM4,27'}/></Field>}
      </fieldset>

      <fieldset><legend>时间控制</legend><div className="fields">
        <Field label="起始时刻"><input required value={draft.start} onChange={e=>set('start',e.target.value)}/></Field>
        <Field label="计算窗口 h"><input required type="number" step="any" value={draft.durationH} onChange={e=>set('durationH',e.target.value)}/></Field>
        <Field label="计算步长 min"><input required type="number" value={draft.dtCompute} onChange={e=>set('dtCompute',e.target.value)}/></Field>
      </div></fieldset>
      <div className="actions"><button className="btn primary" disabled={busy}>保存项目</button></div>
    </form>
  </Card>
}

/** What was actually submitted, so a run can be traced back to its inputs. */
function ProjectSummary({project}:{project:HydroProject}){
  const config = project.config as HydroRow
  const hydro = (config.hydro||{}) as HydroRow
  const rain = (hydro.rainfall||{}) as HydroRow
  const formula = (rain.formula||{}) as HydroRow
  const loss = (hydro.loss||{}) as HydroRow
  const transform = (hydro.transform||{}) as HydroRow
  const control = (hydro.control||{}) as HydroRow
  const bridges = (config.bridges||[]) as HydroRow[]
  const lagTable = (transform.lag_table||{}) as Record<string,unknown>
  const periods = (rain.return_periods||[]) as unknown[]
  const durations = (rain.durations_min||[]) as unknown[]
  const items:[string,string][] = [
    ['DEM', `${((config.dem_inputs||[]) as unknown[]).length} 个文件`],
    ['桥位', bridges.length ? `${bridges.length} 个（${bridges.map(row=>String(row.bridge_id)).join('、')}）`
      : `文件 ${display(config.bridges_file)}`],
    ['坐标系', config.crs ? String(config.crs) : '沿用 DEM'],
    ['雨量', rain.mode==='formula'
      ? `公式 a=${display(formula.a)} b_T=${display(formula.b_T)} b_D=${display(formula.b_D)} ×${display(formula.factor)}`
      : `直接给定 ${((rain.depths||[]) as unknown[]).length} 组`],
    ['重现期 / 历时', `${periods.join('、')} 年 / ${durations.join('、')} min`],
    ['CN', `${display(loss.cn)}（${display(loss.cn_source)}）`],
    ['Lag', transform.lag_mode==='table'
      ? `逐桥表 ${Object.keys(lagTable).length} 个`
      : `${display(transform.tc_method)} × ${display(transform.lag_factor)}（未率定）`],
    ['时间窗', `${display(control.start)} 起 ${display(control.duration_h)} h，步长 ${display(control.dt_min)} min`],
  ]
  return <dl className="hydro-facts">{items.map(([term,value])=>
    <div key={term}><dt>{term}</dt><dd>{value}</dd></div>)}</dl>
}

/** A destructive action that needs a second, explicit click. */
function ConfirmButton({label,confirmLabel,onConfirm,disabled}:{
  label:string;confirmLabel:string;onConfirm:()=>void;disabled?:boolean
}){
  const [armed,setArmed]=useState(false)
  if(!armed) return <button className="btn" disabled={disabled} onClick={()=>setArmed(true)}><Trash2/>{label}</button>
  return <span className="hydro-confirm">
    <button className="btn danger" disabled={disabled} onClick={()=>{setArmed(false);onConfirm()}}>{confirmLabel}</button>
    <button className="btn" onClick={()=>setArmed(false)}>取消</button>
  </span>
}

const STATISTICS_COLUMNS:Column<HydroRow>[] = [
  {key:'scenario_id',header:'工况'},{key:'bridge_id',header:'桥位'},
  {key:'T_text',header:'T',unit:'年'},{key:'D_text',header:'历时',unit:'min'},
  {key:'Qpeak_text',header:'洪峰',unit:'m³/s'},{key:'t_peak_text',header:'峰时',unit:'min'},
  {key:'V_text',header:'洪量',unit:'m³'},{key:'deviation_text',header:'V 偏差',unit:'%'},
  {key:'evidence_status',header:'证据',chip:true,labels:{...STATUS_LABELS,...EVIDENCE_LABELS}},
]
const ENVELOPE_COLUMNS:Column<HydroRow>[] = [
  {key:'bridge_id',header:'桥位'},{key:'T_text',header:'T',unit:'年'},
  {key:'tested_durations_min',header:'已测试历时',unit:'min'},
  {key:'Qpeak_envelope_text',header:'包络洪峰',unit:'m³/s'},
  {key:'controlling_D_text',header:'控制历时候选',unit:'min'},
  {key:'envelope_evidence_status',header:'证据',chip:true,labels:{...STATUS_LABELS,...EVIDENCE_LABELS}},
  {key:'note',header:'说明'},
]
const AREA_COLUMNS:Column<HydroRow>[] = [
  {key:'bridge_id',header:'桥位'},{key:'scenario_id',header:'工况'},
  {key:'area_geometry_text',header:'GIS 几何面积',unit:'km²'},
  {key:'area_hms_input_text',header:'送入 HMS 面积',unit:'km²'},
  {key:'area_diagnostic_text',header:'诊断面积',unit:'km²'},
  {key:'deviation_hms_text',header:'HMS−GIS',unit:'%'},
  {key:'deviation_diagnostic_text',header:'诊断−HMS',unit:'%'},{key:'note',header:'说明'},
]
const PARAMETER_COLUMNS:Column<HydroRow>[] = [
  {key:'bridge_id',header:'桥位',sticky:true},{key:'hms_name',header:'HMS 元素'},
  {key:'area_hms_input_text',header:'送入 HMS 面积',unit:'km²'},
  {key:'cn',header:'CN'},{key:'ia_mm',header:'Ia',unit:'mm'},
  {key:'impervious_pct',header:'不透水',unit:'%'},
  {key:'lag_min',header:'Lag',unit:'min'},{key:'prf',header:'PRF'},
  {key:'baseflow',header:'基流',labels:BASEFLOW_LABELS},
  {key:'longest_path_m',header:'最长流路',unit:'m'},
  {key:'path_status',header:'流路状态',chip:true,labels:{...STATUS_LABELS,...PATH_STATUS_LABELS}},
  {key:'parameter_source',header:'参数来源',labels:PARAMETER_SOURCE_LABELS},
  {key:'review_status',header:'复核',chip:true,labels:{...STATUS_LABELS,...REVIEW_STATUS_LABELS}},
]

function ResultsPanel({run}:{run:HydroRun}){
  const [data,setData]=useState<HydroResults|null>(null)
  const [failed,setFailed]=useState('')
  useEffect(()=>{
    let live=true
    hydroGet<HydroResults>('runs/'+encodeURIComponent(run.run_id)+'/results')
      .then(result=>{if(live){setData(result);setFailed('')}})
      .catch(error=>{if(live)setFailed(error instanceof Error?error.message:String(error))})
    return ()=>{live=false}
  },[run.run_id,run.status])
  if(failed) return <Card title="计算结果" icon={<FileDown/>}><p className="muted">读取结果失败：{failed}</p></Card>
  if(!data) return <Card title="计算结果" icon={<FileDown/>}><p className="muted">正在读取本次运行的结果…</p></Card>
  if(!data.available) return <Card title="计算结果" icon={<FileDown/>}><p className="muted">{data.reason}</p></Card>
  const counts=data.counts||{}
  // The pending list must match the "待核定" count, which adds S11's QA items
  // to S12's own checks; both come from the same report payload.
  const layers=(data.qa?.layers??{}) as Record<string,HydroRow[]>
  const review=[
    ...data.stage_checks.filter(check=>check.status==='needs_review'),
    ...Object.values(layers).flat().filter(item=>String(item.status)==='needs_review'),
  ]
  const base=`/api/hydro/runs/${run.run_id}`
  return <>
    <Card title="成果概览" icon={<FileDown/>}>
      <div className="hydro-summary">
        <Chip>桥位 {counts.bridges??0}</Chip>
        <Chip>工况 {counts.scenarios??0}</Chip>
        <Chip>案例 {counts.cases??0}</Chip>
        <Chip verdict={counts.cases_complete===counts.cases?'ok':'warn'}>完整 {counts.cases_complete??0}</Chip>
        {!!counts.cases_peak_only && <Chip verdict="warn">仅峰值 {counts.cases_peak_only}</Chip>}
        {!!counts.cases_failed && <Chip verdict="fail">失败 {counts.cases_failed}</Chip>}
        {!!counts.cases_not_run && <Chip>未运行 {counts.cases_not_run}</Chip>}
        <Chip verdict={counts.review_items?'warn':'ok'}>待核定 {counts.review_items??0}</Chip>
      </div>
      <p className="muted">全部数值取自 S12 生成的 report_payload.json，与报告使用同一份数据；空值表示该案例没有这项结果，不按 0 处理。</p>
      {review.length>0 && <ul className="hydro-checks">{review.map((check,index)=>
        <li key={`${String(check.id)}-${index}`}><Chip verdict="warn">待核定</Chip><b>{String(check.id)}</b><span>{String(check.detail)}</span></li>)}</ul>}
      {data.figures.length>0 && <div className="actions">{data.figures.map(figure=>
        <a key={figure.id} className="text-button" target="_blank" rel="noreferrer"
           href={`${base}/file/S13_figures/${encodeURIComponent(figure.file)}`}>{figure.title_zh}</a>)}</div>}
    </Card>
    <Card title="模型参数与采用依据" icon={<FileText/>}>
      <p className="muted">参数取自 S06 采用表，与送入 HEC-HMS 的数值同源；「未率定推导」表示按公式推导、未经实测率定。</p>
      <DataTable columns={PARAMETER_COLUMNS} rows={data.bridges||[]} format={display} empty="没有记录。"/>
    </Card>
    <Card title="逐工况统计" icon={<FileText/>}><DataTable columns={STATISTICS_COLUMNS} rows={data.statistics} format={display} empty="没有记录。"/></Card>
    <Card title="已测试历时包络" icon={<FileText/>}><DataTable columns={ENVELOPE_COLUMNS} rows={data.envelopes} format={display} empty="没有记录。"/></Card>
    <Card title="面积三列审计" icon={<FileText/>}><DataTable columns={AREA_COLUMNS} rows={data.area_audit} format={display} empty="没有记录。"/></Card>
    <Card title="人工闸门与说明" icon={<ShieldCheck/>}>
      <ul className="hydro-checks">{data.manual_gates.map(gate=>
        <li key={gate.item}><Chip verdict="warn">人工</Chip><b>{gate.item}</b><span>{gate.detail}</span></li>)}</ul>
      <ul className="hydro-notes">{data.notes.map(note=><li key={note}>{note}</li>)}</ul>
    </Card>
  </>
}

function StageBoard({run,busy,note,setNote,onRerun,onAck}:{
  run:HydroRun;busy:boolean;note:string;setNote:(v:string)=>void
  onRerun:(stage:string)=>void;onAck:(stage:string)=>void
}){
  const running = run.status==='running'
  if(!run.stages.length) return <p className="muted">本次运行没有可执行的阶段。阶段实现注册后重新开始分析，这里会逐阶段列出检查结果与产物。</p>
  const counts=run.stages.reduce<Record<string,number>>((acc,stage)=>{acc[stage.status]=(acc[stage.status]||0)+1;return acc},{})
  const order=['running','needs_review','failed','needs_data','interrupted','complete','reused','pending','blocked']
  return <>
    <div className="hydro-summary">
      <Chip>共 {run.stages.length} 个阶段</Chip>
      {order.filter(status=>counts[status]).map(status=>
        <Chip key={status} verdict={verdictOf(status)}>{STATUS_LABELS[status]||status} {counts[status]}</Chip>)}
    </div>
    <div className="hydro-stages">{run.stages.map(stage=>{
    const checks = stage.checks||[]
    const open = ['running','failed','needs_review','interrupted'].includes(stage.status)
    const attention = checks.filter(check=>check.status!=='pass')
    const passing = checks.filter(check=>check.status==='pass')
    const checkRow = (check:{id:string;status:string;detail:string})=>
      <li key={check.id}><Chip verdict={verdictOf(check.status)}>{CHECK_LABELS[check.status as keyof typeof CHECK_LABELS]||check.status}</Chip>
        <b>{check.id}</b><span>{check.detail}</span></li>
    return <details key={stage.stage} className="hydro-stage" data-status={stage.status} open={open}>
      <summary>
        <Chip verdict={verdictOf(stage.status)}>{STATUS_LABELS[stage.status]||stage.status}</Chip>
        <b>{STAGE_TITLES[stage.stage]||stage.stage}</b>
        <small className="mono">{stage.stage}</small>
        {stage.message && <small>{stage.message}</small>}
      </summary>
      {attention.length>0 && <ul className="hydro-checks">{attention.map(checkRow)}</ul>}
      {passing.length>0 && <details className="hydro-passing">
        <summary>其余 {passing.length} 项检查通过</summary>
        <ul className="hydro-checks">{passing.map(checkRow)}</ul>
      </details>}
      <div className="actions">
        <a className="text-button" target="_blank" rel="noreferrer" href={`/api/hydro/runs/${run.run_id}/manifest/${stage.stage}`}>阶段清单</a>
        {(stage.outputs||[]).slice(0,10).map(name=>
          <a key={name} className="text-button" target="_blank" rel="noreferrer"
             href={`/api/hydro/runs/${run.run_id}/file/${stage.stage}/${name.split('/').map(encodeURIComponent).join('/')}`}>{name}</a>)}
      </div>
      <div className="actions">
        <button className="btn" disabled={busy||running} onClick={()=>onRerun(stage.stage)}><RotateCcw/>从此阶段重跑</button>
        {stage.status==='needs_review' && stage.blocking && <>
          <input value={note} onChange={e=>setNote(e.target.value)} placeholder="核定说明（必填）"/>
          <button className="btn primary" disabled={busy||!note.trim()} onClick={()=>onAck(stage.stage)}><ShieldCheck/>确认核定</button>
        </>}
      </div>
    </details>
  })}</div>
  </>
}

function ReportLinks({run}:{run:HydroRun}){
  const done=(name:string)=>{
    const stage=run.stages.find(item=>item.stage===name)
    return !!stage&&(stage.status==='complete'||stage.status==='reused')
  }
  const report=done('S14_report'),release=done('S15_release')
  const base=`/api/hydro/runs/${run.run_id}`
  return <>
    {report||release ? <div className="actions">
      {report && <a className="btn primary" target="_blank" rel="noreferrer" href={`${base}/report.pdf`}><FileText/>预览报告 PDF</a>}
      {report && <a className="btn" href={`${base}/report.pdf?download=1`}><FileDown/>下载 PDF</a>}
      {release && <a className="btn" target="_blank" rel="noreferrer" href={`${base}/release`}>发布清单</a>}
    </div> : <p className="muted">本次运行尚未生成报告与发布清单。</p>}
    {!report && release && <p className="muted">报告 PDF 尚未生成（S14 未完成），因此不提供下载。</p>}
    <p className="muted">报告、图件与发布清单由 S11–S15 生成，只有已完成的阶段才提供链接。可在「阶段看板」查看每阶段的检查结果与产物。</p>
  </>
}

export function HydroPage(){
  const [env,setEnv]=useState<HydroEnv|null>(null)
  const [projects,setProjects]=useState<HydroProjectRow[]>([])
  const [projectId,setProjectId]=useState(()=>localStorage.getItem('famidas.hydro.project')||'')
  const [project,setProject]=useState<HydroProject|null>(null)
  const [runId,setRunId]=useState(()=>localStorage.getItem('famidas.hydro.run')||'')
  const [run,setRun]=useState<HydroRun|null>(null)
  const [tab,setTab]=useState<Tab>('project')
  const [draft,setDraft]=useState<HydroDraft>(initialDraft)
  const [stopAfter,setStopAfter]=useState('')
  const [note,setNote]=useState('')
  const [error,setError]=useState(''),[busy,setBusy]=useState(false)

  const loadEnv=useCallback(async()=>setEnv(await hydroGet<HydroEnv>('env')),[])
  const loadProjects=useCallback(async()=>{
    const data=await hydroGet<{projects:HydroProjectRow[]}>('projects');setProjects(data.projects);return data.projects
  },[])
  const loadProject=useCallback(async(id:string)=>{
    if(!id){setProject(null);return null}
    const data=await hydroGet<HydroProject>('projects/'+encodeURIComponent(id));setProject(data);return data
  },[])
  const loadRun=useCallback(async(id:string)=>{
    if(!id){setRun(null);return null}
    const data=await hydroGet<HydroRun>('runs/'+encodeURIComponent(id));setRun(data);return data
  },[])

  useEffect(()=>{
    loadEnv().catch(e=>setError(e.message))
    loadProjects().then(list=>{if(!projectId&&list.length)setProjectId(list[0].id)}).catch(e=>setError(e.message))
  },[loadEnv,loadProjects])
  useEffect(()=>{
    if(!projectId){setProject(null);return}
    localStorage.setItem('famidas.hydro.project',projectId)
    loadProject(projectId).then(data=>{
      if(!data)return
      const known=data.runs.some(row=>row.id===runId)
      setRunId(known?runId:(data.runs[0]?.id||''))
    }).catch(e=>setError(e.message))
  },[projectId,loadProject])
  useEffect(()=>{
    if(!runId){setRun(null);return}
    localStorage.setItem('famidas.hydro.run',runId)
    loadRun(runId).catch(e=>{
      // A run that no longer exists (workspace rebuilt, deleted in another tab) is
      // not something the user has to act on; only clear the stale selection.
      if(String(e?.message||'').includes('不存在')){
        setRunId(current=>current===runId?'':current)
        setRun(current=>current&&current.run_id===runId?null:current)
      } else setError(e.message)
    })
  },[runId,loadRun])
  useEffect(()=>{
    if(run?.status!=='running')return
    const timer=setInterval(()=>{loadRun(runId).catch(()=>{})},2500)
    return ()=>clearInterval(timer)
  },[run?.status,runId,loadRun])

  async function task(fn:()=>Promise<void>){
    setBusy(true);setError('')
    try{await fn()}catch(e){setError(e instanceof Error?e.message:String(e))}finally{setBusy(false)}
  }
  const save=()=>task(async()=>{
    const created=await hydroPost<{id:string}>('projects',{config:buildConfig(draft),bridges_csv:draft.bridgesText.trim()||undefined})
    await loadProjects();setProjectId(created.id);setTab('run')
  })
  const start=()=>task(async()=>{
    const started=await hydroPost<{run_id:string}>('projects/'+encodeURIComponent(projectId)+'/run',{stop_after:stopAfter||null})
    await loadProject(projectId);setRunId(started.run_id);await loadRun(started.run_id)
  })
  const resume=()=>task(async()=>{await hydroPost('runs/'+encodeURIComponent(runId)+'/resume');await loadRun(runId)})
  const cancel=()=>task(async()=>{await hydroPost('runs/'+encodeURIComponent(runId)+'/cancel');await loadRun(runId)})
  const rerun=(stage:string)=>task(async()=>{
    await hydroPost('runs/'+encodeURIComponent(runId)+'/rerun',{stage});await loadRun(runId)
  })
  const acknowledge=(stage:string)=>task(async()=>{
    await hydroPost('runs/'+encodeURIComponent(runId)+'/acknowledge',{stage,note:note.trim()})
    setNote('');await loadRun(runId)
  })
  const removeRun=()=>task(async()=>{
    await hydroDelete('runs/'+encodeURIComponent(runId))
    setRunId('');setRun(null);await loadProject(projectId)
  })
  const removeProject=()=>task(async()=>{
    await hydroDelete('projects/'+encodeURIComponent(projectId))
    setProjectId('');setProject(null);setRunId('');setRun(null)
    const list=await loadProjects()
    if(list.length)setProjectId(list[0].id)
  })

  return <>
    {error && <Notice tone="fail" items={[error]} onDismiss={()=>setError('')}/>}
    {busy && <Notice tone="info" items={['正在处理，请稍候…']}/>}
    <Tabs value={tab} options={[
      {value:'project',label:'项目与输入'},
      {value:'run',label:'阶段执行'},
      {value:'report',label:'结果与报告'},
    ]} onChange={next=>setTab(next as Tab)}/>

    {tab==='project' && <>
      <EnvPanel env={env} busy={busy} onRefresh={()=>task(async()=>{await loadEnv()})}/>
      <Card title="水文项目库" icon={<FileText/>} action={
        <ConfirmButton label="删除所选项目" confirmLabel="确认删除该项目" disabled={busy||!projectId}
                       onConfirm={removeProject}/>}>
        <div className="samples hydro-projects">{projects.map(row=>
          <button key={row.id} className={row.id===projectId?'selected':''} onClick={()=>{setProjectId(row.id);setTab('run')}}>
            <div><strong>{row.name}</strong><small>{row.id} · {row.updated}</small></div>
          </button>)}</div>
        {!projects.length && <p className="muted">还没有水文项目。在下方填写 DEM、桥位与水文数据后保存。</p>}
        {projectId && <p className="muted">删除项目会连同它的 project.json 一起移除；该项目若还有运行记录，需先删除这些运行。</p>}
      </Card>
      <ProjectForm draft={draft} setDraft={setDraft} onSave={save} busy={busy}/>
    </>}

    {tab==='run' && <>
      <Card title="运行控制" icon={<Play/>}>
        {!project && <p className="muted">先在「项目与输入」选择或新建项目。</p>}
        {project && <div className="fields">
          <Field label="当前项目"><select value={projectId} onChange={e=>setProjectId(e.target.value)}>
            {projects.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
          <Field label="运行"><select value={runId} onChange={e=>setRunId(e.target.value)}>
            <option value="">（未选择）</option>
            {project.runs.map(row=><option key={row.id} value={row.id}>{row.id.slice(0,8)} · {STATUS_LABELS[row.status]||row.status} · {row.created}</option>)}</select></Field>
          <Field label="执行范围"><select value={stopAfter} onChange={e=>setStopAfter(e.target.value)}>
            <option value="">全部阶段（S00–S15）</option>
            {(env?.stages.order||[]).map(stage=><option key={stage} value={stage}>执行到 {STAGE_TITLES[stage]||stage}</option>)}</select></Field>
        </div>}
        {project && <div className="actions">
          <button className="btn primary" disabled={busy||run?.status==='running'} onClick={start}><Play/>开始分析</button>
          <button className="btn" disabled={busy||!runId||run?.status==='running'} onClick={resume}><RefreshCw/>继续未完成阶段</button>
          {run?.status==='running' && <button className="btn danger" disabled={busy} onClick={cancel}><Square/>停止本次运行</button>}
          {runId && run?.status!=='running' && <ConfirmButton label="删除这次运行" confirmLabel="确认删除运行及全部产物"
                                                               disabled={busy} onConfirm={removeRun}/>}
        </div>}
        {run && <p className="status-label">运行 {run.run_id.slice(0,8)}：{STATUS_LABELS[run.status]||run.status}{run.message?' · '+run.message:''}</p>}
        {run && run.missing.length>0 && <Notice items={['以下阶段尚未实现：'+run.missing.map(s=>STAGE_TITLES[s]||s).join('、')]}/>}
        {project && <ProjectSummary project={project}/>}
      </Card>
      {run && <Card title="阶段看板" icon={<Waves/>}><StageBoard run={run} busy={busy} note={note} setNote={setNote} onRerun={rerun} onAck={acknowledge}/></Card>}
    </>}

    {tab==='report' && <>
      <Card title="结果与报告" icon={<FileDown/>}>
        {!run && <p className="muted">完成一次运行后可在此查看报告与发布清单。</p>}
        {run && <ReportLinks run={run}/>}
      </Card>
      {run && <ResultsPanel run={run}/>}
    </>}
  </>
}
