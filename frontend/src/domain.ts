/** Domain types and the API client.
 *
 * The types describe what the workbench actually returns, so a page that
 * reads a field the backend does not send fails at the type level rather
 * than at runtime.
 */

export type Row = Record<string, unknown>

/* --- Navigation ---------------------------------------------------------- */

export type Page =
  | 'overview' | 'import' | 'bridge' | 'model'
  | 'loads' | 'checks' | 'report' | 'connection' | 'hydro'

export const titles: Record<Page, string> = {
  overview: '项目总览',
  import: '数据导入',
  bridge: '全桥建模',
  model: '模型检查',
  loads: '荷载与组合',
  checks: '验算结果',
  report: '计算书',
  connection: 'MIDAS 连接',
  hydro: '水文分析',
}

export const hints: Record<Page, string> = {
  overview: '工程概况、建模进度与待办事项。',
  import: '从方案设计师读取工程目录，自动识别主梁与下部结构。',
  bridge: '上下部结构合模、坐标统一、支座选型与刚度入模。',
  model: '核对节点、单元、连接方式与 MIDAS 写入请求。',
  loads: '作用分类、主导作用与荷载组合。',
  checks: '关键部位验算、公式推导与利用率。',
  report: '预览、导出与打印计算书。',
  connection: '管理本机 Civil NX 的 API 连接。',
  hydro: '水文分析模块。',
}

/* --- Records ------------------------------------------------------------- */

export const labels: Record<string, string> = {
  sections: '截面', materials: '材料', supports: '支座', connections: '连接',
  reinforcement: '普通钢筋', tendons: '预应力钢束', nodes: '节点', elements: '梁单元',
  bearing_links: '支座连接',
}

export interface Node { id: number; x: number; y: number; z: number; member?: string; station_m?: number; label?: string; submodel?: string }
export interface Element { id: number; i: number; j: number; section: number; material?: number; member?: string; vertical?: boolean; angle_deg?: number }
export interface Ring { hole: boolean; points: number[][] }
export interface Section {
  id: number; name: string; type: string
  width_m?: number; height_m?: number
  area_m2?: number; iy_m4?: number; iz_m4?: number; j_m4?: number
  rings?: Ring[]
  material_id?: number | null
}
export interface Support { id?: number; node?: number; station_m?: number; name?: string; restraint?: string; spring?: number[]; source?: string }
export interface Model { nodes: Node[]; elements: Element[]; sections: Section[]; supports: Support[] }

export interface Connection { connected: boolean; message: string }

export interface Catalog {
  defaultId: string
  projects: { id: string; name: string; filename: string; created: string }[]
  samples: { key: string; name: string; source: string }[]
  connection: Connection
}

export interface Project {
  id: string; name: string; description: string
  source: { format: string; sha256: string; encoding: string }
  spans: number[]; filename: string; schema: string
  counts: Record<string, number>
}

export interface Combo {
  name: string; family: string; leading?: string; equation: string
  terms: { case: string; factor: number; analysis: string; representation?: string }[]
}

export interface Rules {
  standard: string
  edition?: string | null
  profile: Row
  load_cases: Row[]
  combinations: Combo[]
  checks: Row[]
  coverage: Row[]
  errors: string[]
  warnings: string[]
  sources: { title: string; url: string }[]
}

export interface Plan { requests: { method: string; path: string; label: string }[]; blockers: string[]; assumptions?: string[] }

export interface Run { id: string; status: string; created: string; message: string }

export interface Benchmark {
  method: string; scope: string
  stations: { case: string; x_m: number; m_knm: number; v_kn: number; uz_mm: number; span: number }[]
  supports: { case: string; x_m: number; rz_kn: number }[]
  checks: Row[]
}

export interface Bundle {
  project: Project
  model: Model
  rules: Rules
  plan: Plan
  run: null | Run
  benchmark: null | Benchmark
  table_names: string[]
  image_count: number
  survey_tracks: number
}

/* --- API ----------------------------------------------------------------- */

export function projectUrl(id: string, standard: string, suffix = '', extra: Record<string, string> = {}) {
  return '/api/projects/' + encodeURIComponent(id) + (suffix ? '/' + suffix : '') +
    '?' + new URLSearchParams({standard, ...extra})
}

export async function api<T>(url: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(url, {
    ...options,
    headers: {'X-Famidas-Request': 'workbench', ...options.headers},
  })
  let data: unknown
  try {
    data = await response.json()
  } catch {
    throw Error(`工作台返回了无法解析的响应（HTTP ${response.status}）`)
  }
  if (!response.ok) {
    const message = (data as {error?: string})?.error
    throw Error(message || `工作台请求失败（HTTP ${response.status}）`)
  }
  return data as T
}

export function post<T>(url: string, value: unknown = {}) {
  return api<T>(url, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(value),
  })
}

export function del<T>(url: string) {
  return api<T>(url, {method: 'DELETE'})
}

/* --- Formatting ---------------------------------------------------------- */

/** Render a value for a table cell or a fact list. */
export function display(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return '—'
    if (Number.isInteger(value)) return String(value)
    const magnitude = Math.abs(value)
    if (magnitude >= 1e6 || (magnitude > 0 && magnitude < 1e-3)) return value.toExponential(3)
    return String(Number(value.toFixed(4)))
  }
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** A number with a unit, for a metric. */
export function quantity(value: unknown, digits = 3): string {
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return '—'
  const text = n.toFixed(digits)
  // Only a fractional part may lose its trailing zeros: 900 must not be
  // printed as 9.
  return text.includes('.') ? text.replace(/\.?0+$/, '') : text
}
