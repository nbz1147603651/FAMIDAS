/** Types and helpers for the hydrology module (routes under /api/hydro). */
import {api, del, post} from '../domain'

export type CheckStatus = 'pass'|'warn'|'fail'|'needs_review'
export interface HydroCheck {id:string;status:CheckStatus;detail:string}
export interface HydroStageState {
  stage:string;status:string;message?:string|null;blocking?:boolean;acknowledged?:boolean
  checks?:HydroCheck[];outputs?:string[];reused?:boolean;updated?:string
}
export interface HydroRun {
  run_id:string;project:string;status:string;created:string;ended?:string|null
  message?:string|null;stages:HydroStageState[];available:string[];missing:string[]
}
export interface HydroRunRow {id:string;status:string;created:string;ended?:string|null;message?:string|null}
export interface HydroTool {name:string;path?:string|null;version?:string|null;ok:boolean;detail?:string}
export interface HydroEnv {
  qgis_root?:string|null;hms_home?:string|null;tools:HydroTool[];grass_algorithms:string[]
  problems:string[]
  stages:{order:string[];available:string[];missing:string[];errors:Record<string,string>}
}
export interface HydroProjectRow {id:string;name:string;created:string;updated:string}
export interface HydroProject extends HydroProjectRow {config:Record<string,unknown>;runs:HydroRunRow[]}

/** Form state of a new project. Everything here becomes project.json. */
export interface HydroDraft {
  projectId:string;name:string;crs:string;demText:string;bridgesText:string;bridgesFile:string
  rainMode:'formula'|'explicit';fA:string;fBT:string;fBD:string;fFactor:string;depthsText:string
  periods:string;durations:string;dtMin:string
  cn:string;cnSource:string;impervious:string
  lagMode:'table'|'tc_formula';lagText:string;tcMethod:string;lagFactor:string;prf:string
  start:string;durationH:string;dtCompute:string
  threshold:string;workingRes:string;snapMax:string
}

export const STAGE_TITLES:Record<string,string> = {
  S00_inventory:'资料登记',S01_terrain:'地形准备',S02_drainage:'流向与汇流累积',S03_outlets:'出口核定',
  S04_basins:'逐桥流域',S05_characteristics:'地形特征',S06_parameters:'参数采用',S07_rainfall:'降雨工况',
  S08_hms_project:'HMS 工程生成',S09_hms_run:'HMS 计算',S10_dss_extract:'DSS 取数',S11_validate:'数值核验',
  S12_summarise:'统计与表格',S13_figures:'图件',S14_report:'LaTeX 编译',S15_release:'验收归档',
}
export const STATUS_LABELS:Record<string,string> = {
  pending:'待执行',running:'执行中',complete:'完成',reused:'复用',failed:'失败',
  needs_review:'待核定',needs_data:'缺少上游成果',interrupted:'已中断',blocked:'未执行',
}
export const CHECK_LABELS:Record<CheckStatus,string> = {pass:'通过',warn:'提示',fail:'未通过',needs_review:'待核定'}
export const EVIDENCE_LABELS:Record<string,string> = {
  complete:'完整',peak_only:'仅峰值',failed:'失败',not_run:'未运行',truncated:'时序截断',
}
/** Vocabularies of the adopted parameter table, so the UI never shows raw codes. */
export const PARAMETER_SOURCE_LABELS:Record<string,string> = {
  gis_derived:'GIS 推导',user_input:'用户输入',inherited:'沿用既有',
  derived_uncalibrated:'未率定推导',pending:'待定',
}
export const REVIEW_STATUS_LABELS:Record<string,string> = {
  pending:'待复核',checked:'已复核',needs_fix:'需修正',
}
export const PATH_STATUS_LABELS:Record<string,string> = {
  ok:'正常',suspicious:'存疑',failed:'未通过',warn:'提示',
}
export const BASEFLOW_LABELS:Record<string,string> = {none:'无'}

export type HydroRow = Record<string,unknown>
/** What a finished run computed, assembled by the backend from the report payload. */
export interface HydroResults {
  available:boolean; run_id:string; reason?:string
  meta:HydroRow; counts:Record<string,number>; notes:string[]
  scenarios:HydroRow[]; bridges:HydroRow[]; statistics:HydroRow[]
  envelopes:HydroRow[]; area_audit:HydroRow[]
  manual_gates:{item:string;detail:string}[]
  stage_checks:{id:string;status:string;detail:string}[]
  /** S11 QA layers; each entry carries id, layer, status and detail. */
  qa:HydroRow
  figures:{id:string;file:string;title_zh:string;source:string}[]
  qa_summary:HydroRow|null; release:HydroRow|null
  report:{exists:boolean;bytes:number}
}

export function hydroUrl(path:string, extra:Record<string,string>={}){
  const query = new URLSearchParams(extra).toString()
  return '/api/hydro/'+path+(query?'?'+query:'')
}
export const hydroGet = <T,>(path:string) => api<T>(hydroUrl(path))
export const hydroPost = <T,>(path:string, value:unknown={}) => post<T>(hydroUrl(path), value)
export const hydroDelete = <T,>(path:string) => del<T>(hydroUrl(path))

export function initialDraft():HydroDraft {
  return {
    projectId:'hydro_project',name:'',crs:'',demText:'',bridgesText:'',bridgesFile:'',
    rainMode:'formula',fA:'',fBT:'',fBD:'',fFactor:'1',depthsText:'',
    periods:'100',durations:'30,60,180,360',dtMin:'5',
    cn:'',cnSource:'',impervious:'0',
    lagMode:'table',lagText:'',tcMethod:'kirpich',lagFactor:'0.6',prf:'484',
    start:'2000-01-01T00:00:00',durationH:'36',dtCompute:'1',
    threshold:'0.02',workingRes:'',snapMax:'50',
  }
}

const numberList = (text:string) => text.split(/[\s,;]+/).filter(Boolean).map(Number)

function parseDepths(text:string){
  return text.split('\n').map(line=>line.trim()).filter(Boolean).map(line=>{
    const [t,d,mm] = line.split(/[\s,;]+/)
    return {T_year:Number(t),D_min:Number(d),rain_total_mm:Number(mm)}
  })
}

function parseLagTable(text:string){
  const table:Record<string,number> = {}
  text.split('\n').map(line=>line.trim()).filter(Boolean).forEach(line=>{
    const [id,minutes] = line.split(/[\s,;]+/)
    if(id && minutes) table[id] = Number(minutes)
  })
  return table
}

/** Turn the form into the project configuration the backend validates. */
export function buildConfig(d:HydroDraft){
  return {
    project_id:d.projectId.trim(), name:d.name.trim()||d.projectId.trim(), crs:d.crs.trim()||null,
    dem_inputs:d.demText.split('\n').map(s=>s.trim()).filter(Boolean),
    bridges_file:d.bridgesFile.trim()||null,
    hydro:{
      rainfall:{
        mode:d.rainMode,
        formula:d.rainMode==='formula'?{a:Number(d.fA),b_T:Number(d.fBT),b_D:Number(d.fBD),factor:Number(d.fFactor||1)}:null,
        depths:d.rainMode==='explicit'?parseDepths(d.depthsText):null,
        return_periods:numberList(d.periods), durations_min:numberList(d.durations),
        dt_min:Number(d.dtMin), pattern:'uniform',
        rain_policy:d.rainMode==='formula'?'formula_full_precision':'explicit',
      },
      loss:{method:'SCS_CN',cn_mode:'uniform',cn:Number(d.cn),cn_source:d.cnSource.trim(),
            ia:'auto_0.2S',impervious_pct:Number(d.impervious||0)},
      transform:{method:'SCS_UH',lag_mode:d.lagMode,
                 lag_table:d.lagMode==='table'?parseLagTable(d.lagText):null,
                 tc_method:d.lagMode==='tc_formula'?d.tcMethod:null,
                 lag_factor:Number(d.lagFactor||0.6),prf:Number(d.prf)},
      baseflow:{method:'none'},
      control:{start:d.start,duration_h:Number(d.durationH),dt_min:Number(d.dtCompute)},
    },
    options:{stream_threshold_km2:Number(d.threshold),
             working_resolution_m:d.workingRes.trim()?Number(d.workingRes):null,
             outlet_snap_max_m:Number(d.snapMax),temp_dir:null},
  }
}
