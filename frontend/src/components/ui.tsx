/** The shared building blocks.
 *
 * Every page is assembled from these, so a change to the way a verdict, a
 * metric or a table looks is made once and applies everywhere.
 */
import type {ReactNode} from 'react'
import {AlertTriangle, Check, CircleAlert, Info, X} from 'lucide-react'

/* --- Card ---------------------------------------------------------------- */

export function Card({title, icon, hint, action, children, body = 'default'}: {
  title?: ReactNode
  icon?: ReactNode
  hint?: ReactNode
  action?: ReactNode
  children: ReactNode
  body?: 'default' | 'tight' | 'flush'
}) {
  return (
    <section className="card">
      {title && (
        <header>
          <h2>{icon}{title}{hint && <span className="hint">{hint}</span>}</h2>
          {action}
        </header>
      )}
      <div className={`card-body ${body === 'default' ? '' : body}`}>{children}</div>
    </section>
  )
}

/* --- Status chip --------------------------------------------------------- */

export type Verdict = 'ok' | 'warn' | 'fail' | 'info' | 'idle'

const VERDICT_ICON: Record<Verdict, ReactNode> = {
  ok: <Check/>,
  warn: <AlertTriangle/>,
  fail: <CircleAlert/>,
  info: <Info/>,
  idle: null,
}

/** The status words the workbench uses, mapped onto the five verdicts.
 *
 * Every page states a status in its own vocabulary; the chip must read the
 * same everywhere, so the wording is resolved here once. */
const VERDICT_BY_WORD: Record<string, Verdict> = {
  ok: 'ok', pass: 'ok', passed: 'ok', complete: 'ok', completed: 'ok',
  reused: 'ok', checked: 'ok', satisfied: 'ok', success: 'ok',
  warn: 'warn', warning: 'warn', partial: 'warn', review: 'warn',
  needs_review: 'warn', suspicious: 'warn', peak_only: 'warn',
  interrupted: 'warn', pending: 'warn', blocked: 'warn', stale: 'warn',
  fail: 'fail', failed: 'fail', error: 'fail', needs_fix: 'fail',
  needs_data: 'fail', exceeded: 'fail', missing: 'fail',
  info: 'info', running: 'info', computing: 'info', started: 'info',
  not_run: 'idle', not_applicable: 'idle', unknown: 'idle',
}

/** A verdict is shown one way everywhere: a colour, a word, nothing else. */
export function Chip({verdict = 'idle', children}: {verdict?: Verdict; children: ReactNode}) {
  return <span className={`chip ${verdict}`}>{VERDICT_ICON[verdict]}{children}</span>
}

/** Map the many words the backend uses onto the five verdicts. */
export function verdictOf(status: unknown): Verdict {
  const text = String(status ?? '').trim()
  const known = VERDICT_BY_WORD[text.toLowerCase()]
  if (known) return known
  if (/满足|通过|已生成|完成|complete|ok|pass/i.test(text)) return 'ok'
  if (/超限|不满足|失败|错误|fail|exceed|error/i.test(text)) return 'fail'
  if (/待补|待核|部分|组合不全|待专项|needs|partial|review/i.test(text)) return 'warn'
  if (/运行|求解中|running/i.test(text)) return 'info'
  return 'idle'
}

/* --- Metric -------------------------------------------------------------- */

export function Metrics({items}: {items: [string, ReactNode, string?][]}) {
  return (
    <div className="metrics">
      {items.map(([label, value, unit]) => (
        <div className="metric" key={label}>
          <span>{label}</span>
          <strong>{value}{unit && <small>{unit}</small>}</strong>
        </div>
      ))}
    </div>
  )
}

/* --- Definition list ----------------------------------------------------- */

export function Facts({rows}: {rows: [string, ReactNode][]}) {
  return (
    <dl className="facts">
      {rows.map(([key, value]) => (
        <div key={key}><dt>{key}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  )
}

/* --- Notice -------------------------------------------------------------- */

export function Notice({tone = 'warn', title, items, onDismiss}: {
  tone?: Verdict
  title?: string
  items: (string | null | undefined)[]
  onDismiss?: () => void
}) {
  const list = items.filter((x): x is string => !!x)
  if (!list.length && !title) return null
  return (
    <div className={`notice ${tone}`} role={tone === 'fail' ? 'alert' : 'status'}>
      {VERDICT_ICON[tone] ?? <Info/>}
      <div style={{flex: 1, minWidth: 0}}>
        {title && <p className="notice-title">{title}</p>}
        {list.map((item, i) => <p key={i}>{item}</p>)}
      </div>
      {onDismiss && (
        <button onClick={onDismiss} aria-label="关闭提示" className="btn ghost small">
          <X/>
        </button>
      )}
    </div>
  )
}

/* --- Empty state --------------------------------------------------------- */

export function Empty({icon, title, hint, action}: {
  icon?: ReactNode
  title: string
  hint?: string
  action?: ReactNode
}) {
  return (
    <div className="empty">
      {icon}
      <b>{title}</b>
      {hint && <small>{hint}</small>}
      {action}
    </div>
  )
}

/* --- Table --------------------------------------------------------------- */

export interface Column<T> {
  key: string
  header: string
  /** Right-align and use the tabular face for anything comparable. */
  numeric?: boolean
  render?: (row: T, index: number) => ReactNode
  width?: string
  /** The unit, written into the header: 洪峰（m³/s）. */
  unit?: string
  /** A word-for-word dictionary for the values of this column. */
  labels?: Record<string, string>
  /** Show the value as a status chip instead of plain text. */
  chip?: boolean
  /** Keep this column in view while the table scrolls sideways. */
  sticky?: boolean
}

export function DataTable<T>({rows, columns, empty = '暂无记录', rowKey, format}: {
  rows: T[]
  columns: Column<T>[]
  empty?: string
  rowKey?: (row: T, index: number) => string
  format?: (value: unknown) => string
}) {
  const show = format ?? ((value: unknown) =>
    value === null || value === undefined || value === '' ? '—' : String(value))
  if (!rows.length) return <p className="muted">{empty}</p>
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {columns.map(c => (
              <th key={c.key} style={c.width ? {width: c.width} : undefined}
                  className={[c.numeric ? 'num' : '', c.sticky ? 'sticky' : ''].filter(Boolean).join(' ')}>
                {c.header}{c.unit ? `（${c.unit}）` : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={rowKey ? rowKey(row, i) : i}>
              {columns.map(c => (
                <td key={c.key}
                    className={[c.numeric ? 'num' : '', c.sticky ? 'sticky' : ''].filter(Boolean).join(' ')}>
                  {c.render ? c.render(row, i) : cellValue(c, row, show)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function cellValue<T>(column: Column<T>, row: T, show: (value: unknown) => string) {
  const raw = (row as Record<string, unknown>)[column.key]
  const label = column.labels && raw !== undefined && raw !== null
    ? (column.labels[String(raw)] ?? show(raw))
    : show(raw)
  if (column.chip) return <Chip verdict={verdictOf(raw)}>{label}</Chip>
  return label
}

/* --- Tabs ---------------------------------------------------------------- */

export function Tabs<T extends string>({value, options, onChange}: {
  value: T
  options: {value: T; label: string; count?: number}[]
  onChange: (next: T) => void
}) {
  return (
    <div className="tabs" role="tablist">
      {options.map(o => (
        <button key={o.value} role="tab" aria-selected={o.value === value}
                onClick={() => onChange(o.value)}>
          {o.label}
          {o.count !== undefined && <span className="count">{o.count}</span>}
        </button>
      ))}
    </div>
  )
}

/* --- Formula trace ------------------------------------------------------- */

export interface TraceStep {
  citation: string
  substituted: string
  output?: string
  unit?: string
  result?: number | string | null
  remark?: string
  verified?: boolean
}

/** The chain a reviewer reads: expression, substituted numbers, result. */
export function Trace({steps}: {steps: TraceStep[]}) {
  if (!steps.length) return <p className="muted">本次计算未记录公式推导过程。</p>
  return (
    <div className="trace">
      {steps.map((step, i) => (
        <div className="trace-step" key={i}>
          <span className="expression">{step.substituted}</span>
          <span className="result">
            {step.output ? `${step.output} = ` : ''}
            {step.result ?? '—'}{step.unit ? ` ${step.unit}` : ''}
          </span>
          <span className="cite">
            {step.citation}
            {step.verified === false && <span className="unverified">　待核实</span>}
            {step.remark && `　${step.remark}`}
          </span>
        </div>
      ))}
    </div>
  )
}
